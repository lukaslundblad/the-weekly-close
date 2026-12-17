import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from weekly_close.llm.client import LLMUnavailableError
from weekly_close.report.model import LensFigure, SectorLens, StockSnapshot
from weekly_close.report.render import render_stock_markdown
from weekly_close.sectors import classify, extract_lens, price_to_nav, schema_for, validated_figures

REPORT = """Interim report January-September 2026
Net asset value per share amounted to SEK 312.40 (287.10) on 30 September.
The loan-to-value ratio was 41.2 per cent.  The interest coverage ratio was 3.1 times."""


class TestClassify(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(classify("INVE-B.ST", "Financial Services", "Asset Management"), "investment")
        self.assertEqual(classify("LATO-B.ST", None, None), "investment")
        self.assertEqual(classify("SHB-A.ST", "Financial Services", "Banks - Regional"), "bank")
        self.assertEqual(classify("CAST.ST", "Real Estate", "Real Estate Services"), "property")
        self.assertIsNone(classify("VOLV-B.ST", "Industrials", "Farm & Heavy Construction Machinery"))

    def test_schema_asks_for_a_value_and_a_quote_per_figure(self):
        schema = schema_for("property")
        self.assertEqual(schema["required"], ["loan_to_value", "interest_coverage", "nav_per_share"])
        self.assertEqual(schema["properties"]["loan_to_value"]["required"], ["value", "quote"])


class TestValidation(unittest.TestCase):
    def test_quotes_must_be_in_the_text_and_percentages_become_fractions(self):
        answer = {
            "loan_to_value": {"value": 41.2, "quote": "The loan-to-value ratio was 41.2 per cent."},
            "interest_coverage": {"value": 3.1, "quote": "The interest coverage ratio was 3.5 times."},  # not in text
            "nav_per_share": {"value": None, "quote": None},
        }
        figures = validated_figures("property", answer, REPORT)
        self.assertEqual([f.key for f in figures], ["loan_to_value"])
        self.assertAlmostEqual(figures[0].value, 0.412)

    def test_whitespace_and_case_do_not_matter(self):
        answer = {"nav_per_share": {"value": 312.4, "quote": "net asset value per share  amounted to SEK 312.40 (287.10)"}}
        self.assertEqual(len(validated_figures("investment", answer, REPORT)), 1)

    def test_bad_shapes_are_ignored(self):
        self.assertEqual(validated_figures("investment", {"nav_per_share": "312"}, REPORT), [])
        self.assertEqual(validated_figures("investment", [], REPORT), [])
        self.assertEqual(validated_figures("investment", {"nav_per_share": {"value": True, "quote": "x"}}, REPORT), [])

    def test_price_to_nav(self):
        figures = [LensFigure("nav_per_share", "NAV", "currency", 300.0, "q")]
        self.assertAlmostEqual(price_to_nav(figures, 270.0), -0.1)
        self.assertIsNone(price_to_nav(figures, None))
        self.assertIsNone(price_to_nav([], 270.0))


ANSWER = json.dumps({"nav_per_share": {"value": 312.4, "quote": "Net asset value per share amounted to SEK 312.40 (287.10) on 30 September."}})


class TestExtract(unittest.TestCase):
    @patch("weekly_close.sectors.is_llm_enabled", return_value=False)
    def test_off_without_an_llm(self, _enabled):
        self.assertIsNone(extract_lens("investment", "Investor", "Q3", "2026-10-15", REPORT, 280.0))

    @patch("weekly_close.sectors._complete", return_value=ANSWER)
    @patch("weekly_close.sectors.is_llm_enabled", return_value=True)
    def test_lens_with_discount_and_cache(self, _enabled, complete):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            lens = extract_lens("investment", "Investor", "Q3 report", "2026-10-15", REPORT, 281.16, cache)
            again = extract_lens("investment", "Investor", "Q3 report", "2026-10-15", REPORT, 281.16, cache)
        self.assertEqual(complete.call_count, 1)  # the second run reused the stored answer
        self.assertEqual(lens, again)
        self.assertEqual(lens.figures[0].value, 312.4)
        self.assertAlmostEqual(lens.price_to_nav, 281.16 / 312.4 - 1)
        self.assertEqual(complete.call_args.kwargs["temperature"], 0.0)

    @patch("weekly_close.sectors._complete", side_effect=LLMUnavailableError("503 overloaded"))
    @patch("weekly_close.sectors.is_llm_enabled", return_value=True)
    def test_unavailable_llm_gives_no_lens(self, _enabled, _complete):
        with self.assertLogs("weekly_close.sectors", level="WARNING"):
            self.assertIsNone(extract_lens("bank", "SHB", "Q3", "2026-10-15", REPORT, 100.0))


class TestRender(unittest.TestCase):
    def test_markdown_shows_figures_quotes_and_discount(self):
        stock = StockSnapshot("INVE-B.ST", currency="SEK", last_close=281.16)
        stock.sector_lens = SectorLens(
            kind="investment", source_title="Interim report Q3", source_day="2026-10-15",
            figures=[LensFigure("nav_per_share", "Net asset value per share", "currency", 312.4, "NAV was SEK 312.40.")],
            price_to_nav=-0.1,
        )
        text = render_stock_markdown(stock)
        self.assertIn("### Sector lens: investment company", text)
        self.assertIn('- Net asset value per share: 312.40 SEK (the share trades at a 10.0% discount to NAV) · *"NAV was SEK 312.40."*', text)
        self.assertIn("*From Interim report Q3 (2026-10-15), read by the AI and checked against the quoted text.*", text)


if __name__ == "__main__":
    unittest.main()


class TestBuilderHook(unittest.TestCase):
    @patch("weekly_close.report.builder.extract_lens", return_value="lens")
    def test_uses_the_newest_financial_report_with_text(self, extract):
        from weekly_close.report.builder import _sector_lens

        releases = [
            {"title": "New CFO", "type": "Other", "content": "x"},
            {"title": "Q3 report", "type": "FinancialReport", "pubDate": "2026-10-15T07:00:00+00:00", "content": REPORT},
            {"title": "Q2 report", "type": "FinancialReport", "content": "older"},
        ]
        snapshot = {"name": "Investor AB", "sector": "Financial Services", "industry": "Asset Management"}
        self.assertEqual(_sector_lens("INVE-B.ST", snapshot, releases, 281.0), "lens")
        args = extract.call_args.args
        self.assertEqual(args[:5], ("investment", "Investor AB", "Q3 report", "2026-10-15", REPORT))

    @patch("weekly_close.report.builder.extract_lens")
    def test_other_sectors_and_missing_text_skip_the_call(self, extract):
        from weekly_close.report.builder import _sector_lens

        self.assertIsNone(_sector_lens("VOLV-B.ST", {"sector": "Industrials"}, [], 1.0))
        self.assertIsNone(_sector_lens("INVE-B.ST", {}, [{"type": "FinancialReport"}], 1.0))
        extract.assert_not_called()
