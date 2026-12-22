import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from weekly_close.report.formatting import format_fraction, text_direction
from weekly_close.report.html import color_changes, main, write_html_report
from weekly_close.report.model import (
    NewsItem,
    Performance,
    RateRow,
    RatesPanel,
    StockSnapshot,
    WeeklyReport,
    WorldMarkets,
    WorldMove,
)
from weekly_close.report.render import quiet_week, render_html
from weekly_close.world import format_world_change


def _report(tickers=("ABC.ST",)) -> WeeklyReport:
    report = WeeklyReport(
        generated="2026-12-06 07:30:00",
        week=49,
        week_year=2026,
        prices_as_of="2026-12-04",
        week_summary=["**Markets this week:** OMXS30 +2.14%."],
        world=WorldMarkets(
            moves=[
                WorldMove("OMX Stockholm 30", "^OMX", "percent", "", 2500.0, 0.004, 0.0214, 0.5, 1.0),
                WorldMove("US 10-year yield", "^TNX", "points", "%", 4.2, 0.05, 0.23, 3.0, 1.0),
                WorldMove("Brent crude", "BZ=F", "percent", "USD", 70.0, -0.01, -0.0483, 0.5, 1.0),
            ],
        ),
    )
    for ticker in tickers:
        report.stocks.append(
            StockSnapshot(
                ticker=ticker,
                currency="SEK",
                last_close=100.0,
                performance=Performance(today=0.001, one_week=-0.0703, six_months=None),
                chart=f"graphs/{ticker}_last_30d.png",
                news=[NewsItem("Headline <script>alert(1)</script>", "Cision", "https://example.com/a-1.5%", True)],
            )
        )
    return report


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.page = render_html(_report())

    def test_page_title_and_layout(self):
        self.assertTrue(self.page.startswith("<!DOCTYPE html>"))
        self.assertIn("<title>The Weekly Close: week 49, 2026</title>", self.page)
        self.assertIn('<div class="overview">\n<section><h2>World markets</h2>', self.page)
        self.assertEqual(self.page.count("<article "), 1)
        self.assertIn('<article id="stock-abcst">', self.page)

    def test_changes_are_coloured_from_the_numbers(self):
        self.assertIn('<span class="up">+2.14%</span>', self.page)
        self.assertIn('<span class="up">+23 bp</span>', self.page)
        self.assertIn('<span class="down">-4.83%</span>', self.page)
        self.assertIn('<span class="down">-7.03%</span>', self.page)
        # Unknown values are not coloured.
        self.assertIn("<li>6 months: N/A</li>", self.page)

    def test_large_moves_are_flagged(self):
        self.assertIn("<strong>Large 1-day move (3.0x typical)</strong>", self.page)

    def test_links_are_not_altered(self):
        self.assertIn('href="https://example.com/a-1.5%"', self.page)

    def test_outside_text_cannot_inject_markup(self):
        self.assertNotIn("<script>", self.page)
        self.assertIn("&lt;script&gt;", self.page)

    def test_dark_mode_and_print_styles(self):
        self.assertIn("@media (prefers-color-scheme: dark)", self.page)
        self.assertIn("@media print", self.page)

    def test_chart_path_stays_relative(self):
        self.assertIn('src="graphs/ABC.ST_last_30d.png"', self.page)


class LeadAndJumpTests(unittest.TestCase):
    def test_week_summary_is_the_lead_and_stocks_get_a_jump_bar(self):
        page = render_html(_report(("ABC.ST", "XYZ.ST")))
        self.assertIn('<section class="lead"><h2>The week in two minutes</h2>', page)
        self.assertIn('<strong>Markets this week:</strong> OMXS30 <span class="up">+2.14%</span>.', page)
        self.assertLess(page.index('class="lead"'), page.index('class="overview"'))
        self.assertIn('<a href="#stock-abcst">ABC.ST</a> <a href="#stock-xyzst">XYZ.ST</a>', page)

    def test_no_jump_bar_for_a_single_stock(self):
        self.assertNotIn('class="jump"', render_html(_report()))

    def test_color_changes_skips_tags(self):
        self.assertEqual(
            color_changes('<a href="/x+1%">up +1.5%</a>'),
            '<a href="/x+1%">up <span class="up">+1.5%</span></a>',
        )


class HonestNumbersTests(unittest.TestCase):
    def test_a_change_that_shows_as_zero_has_no_sign_or_colour(self):
        self.assertEqual(format_fraction(-0.00001, signed=True), "0.00%")
        self.assertEqual(format_world_change(-0.001, "points"), "0 bp")
        for text, css in (("0 bp", ""), ("-0 bp", ""), ("-1 bp", "down"), ("+0.01%", "up"), ("N/A", "")):
            self.assertEqual(text_direction(text), css)

    def test_a_small_rate_move_is_not_coloured(self):
        report = _report()
        report.rates = RatesPanel(rows=[RateRow("Government bond, 2 years", 0.0269, -0.00003, "2026-12-04")])
        self.assertIn('<td align="right">0 bp</td>', render_html(report))

    def test_a_quiet_week_only_claims_what_was_checked(self):
        report = _report()
        self.assertIn("no insider buying", quiet_week(report))
        report.insiders_failed = True
        report.stocks.append(StockSnapshot(ticker="BAD.ST", error="ValueError"))
        text = quiet_week(report)
        self.assertNotIn("no insider buying", text)
        self.assertIn("Insider purchases could not be checked", text)
        self.assertIn("Not checked: BAD.ST.", text)


class FileTests(unittest.TestCase):
    def test_writes_next_to_the_report_from_its_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = _report().save(Path(tmp) / "weekly_close_2026-12-06.json")
            markdown = data.with_suffix(".md")
            markdown.write_text("# report", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main([str(markdown)]), 0)
            html_path = data.with_suffix(".html")
            self.assertIn("week 49, 2026", html_path.read_text(encoding="utf-8"))
            self.assertEqual(write_html_report(data), html_path)
            self.assertIn(str(html_path), out.getvalue())

    def test_old_report_without_data_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            markdown = Path(tmp) / "daily_report_2026-11-01.md"
            markdown.write_text("# old", encoding="utf-8")
            with redirect_stdout(io.StringIO()), self.assertRaises(FileNotFoundError):
                write_html_report(markdown)


if __name__ == "__main__":
    unittest.main()
