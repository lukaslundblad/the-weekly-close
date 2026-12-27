"""Beginner mode: the glossary file, the rule-based lines, and how each output shows them."""
import re
import shutil
import tempfile
import unittest
from importlib import resources
from pathlib import Path
from unittest.mock import MagicMock, patch

from report_fixture import TICKERS, offline_report, seed_seen_news

from weekly_close.report import explain
from weekly_close.report.builder import generate_weekly_report, report_audience
from weekly_close.report.glossary import DOC_PATH, load_glossary, parse_glossary, render_glossary_markdown
from weekly_close.report.model import (
    InsiderBuying,
    InsiderPurchase,
    Metrics,
    Performance,
    ShortInterest,
    StockSnapshot,
    WeeklyReport,
)
from weekly_close.report.render import render_html, render_markdown, render_web_edition

TEMPLATES = resources.files("weekly_close.report").joinpath("templates")


def _stock(ticker="ABC.ST", **metrics) -> StockSnapshot:
    return StockSnapshot(
        ticker=ticker,
        currency="SEK",
        last_close=205.0,
        performance=Performance(0.01, 0.02, 0.1),
        metrics=Metrics(**metrics),
    )


class GlossaryTests(unittest.TestCase):
    def test_doc_is_generated_from_the_toml(self):
        self.assertEqual(
            DOC_PATH.read_text(encoding="utf-8"),
            render_glossary_markdown(),
            "docs/metrics-glossary.md is out of date: run uv run python -m weekly_close.report.glossary",
        )

    def test_every_term_the_templates_explain_has_a_plain_entry(self):
        glossary = load_glossary()
        used = set()
        for template in TEMPLATES.iterdir():
            used |= set(re.findall(r'tip\("(\w+)"\)', template.read_text(encoding="utf-8")))
        self.assertGreater(len(used), 15)
        for key in sorted(used):
            self.assertIn(key, glossary, f"no glossary entry for {key}")
            self.assertTrue(glossary[key].plain, f"no plain definition for {key}")

    def test_every_explained_line_has_a_plain_entry(self):
        glossary = load_glossary()
        stock = _stock(volatility=0.3)
        stock.short_interest = ShortInterest(0.02, "2026-12-03", 0.01)
        stock.insider_buying = InsiderBuying([InsiderPurchase("2026-12-02", "A", "CEO", 10, 1.0, "SEK", 10.0)], 1)
        for line in explain.explain_stock(stock):
            self.assertTrue(glossary[line.term].plain, line.term)

    def test_plain_definitions_stay_short(self):
        for term in load_glossary().terms.values():
            for sentence in re.split(r"(?<=[.!?])\s+", term.plain):
                self.assertLessEqual(len(sentence.split()), 30, f"{term.key}: {sentence}")

    def test_duplicate_keys_are_refused(self):
        text = 'title="t"\nintro="i"\nnote="n"\n[[section]]\nname="S"\n' + (
            '[[section.term]]\nkey="a"\nname="A"\nmeaning="m"\n' * 2
        )
        with self.assertRaisesRegex(ValueError, "used twice"):
            parse_glossary(text)


class LineTests(unittest.TestCase):
    def test_volatility_bands(self):
        self.assertIn("calm", explain.volatility_line(0.12))
        self.assertIn("about normal", explain.volatility_line(0.25))
        self.assertIn("bumpy", explain.volatility_line(0.5))
        self.assertIsNone(explain.volatility_line(None))

    def test_drawdown(self):
        self.assertIn("15% below its earlier high", explain.drawdown_line(-0.154))
        self.assertIn("has not fallen", explain.drawdown_line(0.0))

    def test_range_uses_the_stocks_own_numbers(self):
        line = explain.range_line(205, 151.2, 214.8, "SEK")
        self.assertTrue(line.startswith("Near the top of its yearly range."))
        self.assertIn("205 kr", line)
        self.assertIn("151 kr", line)
        self.assertIn("as low as", explain.range_line(10, 9.5, 30, "USD"))
        self.assertIn("USD", explain.range_line(10, 9.5, 30, "USD"))
        self.assertIsNone(explain.range_line(10, None, 30, "SEK"))

    def test_pe_with_and_without_the_watchlist_middle(self):
        self.assertEqual(
            explain.pe_line(18.4, "SEK", 16.0),
            "You pay 18.4 kr for every 1 kr the company earned over the last year. "
            "That is in the usual range. The middle of your watchlist is 16.0.",
        )
        self.assertIn("high", explain.pe_line(40, "SEK"))
        self.assertIsNone(explain.pe_line(-3, "SEK"))

    def test_short_interest_change(self):
        line = explain.short_line(ShortInterest(0.028, "2026-12-03", 0.016))
        self.assertEqual(
            line, "2.8% of the shares are borrowed and sold by investors who profit if the price falls, "
            "up from 1.2% last week."
        )
        self.assertIn("Few or no", explain.short_line(ShortInterest(None, None)))

    def test_cluster_buy(self):
        purchase = InsiderPurchase("2026-12-02", "A", "CEO", 10, 1.0, "SEK", 10.0)
        line = explain.insider_line(InsiderBuying([purchase, purchase], people=2, cluster=True))
        self.assertTrue(line.startswith("2 different people who run the company"))

    def test_margin_and_roic(self):
        self.assertEqual(
            explain.margin_line(0.121, -0.0143),
            "Of every 100 kr in sales, about 12 kr was left as operating profit last year, "
            "down from about 14 kr the year before.",
        )
        self.assertIn("above the 8 to 10%", explain.roic_line(0.12))
        self.assertIn("below", explain.roic_line(0.05))

    def test_watchlist_middle_needs_three_stocks(self):
        report = WeeklyReport("2026-12-06 07:30:00", 49, 2026, "2026-12-04")
        report.stocks = [_stock("A", pe_ratio=10), _stock("B", pe_ratio=20)]
        self.assertIsNone(explain.peers_of(report).pe_ratio)
        report.stocks.append(_stock("C", pe_ratio=30))
        self.assertEqual(explain.peers_of(report).pe_ratio, 20)

    def test_risk_comes_first_and_a_stock_without_prices_has_none(self):
        lines = explain.explain_stock(_stock(pe_ratio=12, volatility=0.3, beta=1.1))
        self.assertEqual([line.term for line in lines], ["volatility", "beta", "pe_ratio"])
        self.assertEqual(explain.explain_stock(StockSnapshot("X", error="no_prices")), [])

    def test_no_line_gives_advice(self):
        stock = _stock(pe_ratio=40, volatility=0.5, max_drawdown=-0.4, momentum_12_1=-0.3, roic=0.02)
        for line in explain.explain_stock(stock):
            self.assertNotRegex(line.text.lower(), r"\b(buy it|sell it|you should|recommend)\b")


class AudienceTests(unittest.TestCase):
    def test_default_and_environment(self):
        with patch.dict("os.environ", {"WEEKLY_CLOSE_AUDIENCE": ""}):
            self.assertEqual(report_audience(), "standard")
        with patch.dict("os.environ", {"WEEKLY_CLOSE_AUDIENCE": "Beginner"}):
            self.assertEqual(report_audience(), "beginner")
        with self.assertRaises(ValueError):
            report_audience("expert")


class RenderTests(unittest.TestCase):
    """The offline fixture report in both audiences."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        seed_seen_news(cls.tmp)
        with offline_report(cls.tmp):
            path = Path(generate_weekly_report(MagicMock(), list(TICKERS), include_outlook=True))
        cls.report = WeeklyReport.load(path.with_suffix(".json"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_standard_output_has_no_beginner_parts(self):
        markdown = render_markdown(self.report)
        self.assertNotIn("What this means", markdown)
        self.assertNotIn("Words in this report", markdown)

    def test_audience_only_decides_whether_the_button_starts_on(self):
        for render in (render_html, render_web_edition):
            with self.subTest(render.__name__):
                standard = render(self.report)
                beginner = render(self.report, audience="beginner")
                self.assertRegex(beginner, r'<input [^>]*id="beginner-mode"[^>]* checked>')
                self.assertEqual(standard, beginner.replace('autocomplete="off" checked>', 'autocomplete="off">'))
                self.assertIn("body:has(#beginner-mode:not(:checked)) :is(.plain, .tip)", standard)

    def test_no_button_without_stocks(self):
        empty = WeeklyReport("2026-12-06 07:30:00", 49, 2026, "2026-12-04")
        for render in (render_html, render_web_edition):
            self.assertNotIn('id="beginner-mode"', render(empty))

    def test_beginner_markdown(self):
        markdown = render_markdown(self.report, "beginner")
        self.assertIn("> **Beginner edition.**", markdown)
        self.assertEqual(markdown.count("#### What this means"), 3)  # the three stocks with prices
        self.assertIn("- You pay 24.3 kr for every 1 kr the company earned over the last year.", markdown)
        words = markdown.split("## Words in this report", 1)[1]
        # Each word once per edition, although both stocks use it.
        self.assertEqual(words.count("**Volatility:**"), 1)
        self.assertIn("**Cluster buy:**", words)
        self.assertTrue(markdown.endswith("\n") and not markdown.endswith("\n\n"))

    def test_beginner_html(self):
        html = render_html(self.report, "beginner")
        self.assertIn('popovertarget="term-pe_ratio" aria-label="What is P/E ratio?"', html)
        # One definition popover per term, however many buttons point at it.
        self.assertEqual(html.count('id="term-pe_ratio"'), 1)
        self.assertGreater(html.count('popovertarget="term-pe_ratio"'), 2)
        self.assertIn('<section class="plain" id="words"><h2>Words in this report</h2>', html)
        self.assertNotIn("<script", html)

    def test_beginner_web_edition(self):
        beginner = render_web_edition(self.report, audience="beginner")
        self.assertIn("weekly-close-beginner-mode", beginner)  # the choice is remembered
        self.assertIn('id="term-volatility" class="term" popover', beginner)
        self.assertIn("What this means", beginner)

    def test_every_popover_target_exists(self):
        html = render_html(self.report, "beginner")
        targets = set(re.findall(r'popovertarget="([\w-]+)"', html))
        ids = set(re.findall(r'id="(term-[\w-]+)"', html))
        self.assertTrue(targets)
        self.assertLessEqual(targets, ids)


class TestInvestmentCompany(unittest.TestCase):
    def test_a_low_pe_is_not_called_low_expectations(self):
        text = explain.pe_line(6.1, "SEK", 22.1, investment_company=True)
        self.assertIn("says little", text)
        self.assertNotIn("expects little growth", text)


if __name__ == "__main__":
    unittest.main()
