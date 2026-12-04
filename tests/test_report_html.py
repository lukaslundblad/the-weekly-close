import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from weekly_close.report.html import main, render_html, write_html_report

REPORT = """# The Weekly Close: market report

*Generated: 2026-12-04 08:00:00*

## World markets

| Market | 1 week |
| --- | ---: |
| OMX Stockholm 30 | +2.14% |
| US 10-year yield | +23 bp |
| Brent crude | -4.83% |

## Watchlist

## ABC.ST

- 1 week: −7.03%
- [Headline <script>alert(1)</script>](https://example.com/a-1.5%) — Cision

![ABC.ST last 30 days](graphs/ABC.ST_last_30d.png)
"""


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.page = render_html(REPORT)

    def test_page_title_and_layout(self):
        self.assertTrue(self.page.startswith("<!DOCTYPE html>"))
        self.assertIn("<title>The Weekly Close: market report</title>", self.page)
        self.assertIn('<div class="overview"><section><h2>World markets</h2>', self.page)
        self.assertEqual(self.page.count("<article "), 1)
        self.assertIn('<article id="stock-abc-st">', self.page)
        # The empty "Watchlist" heading is dropped; the stock is a card.
        self.assertNotIn("<h2>Watchlist</h2>", self.page)

    def test_changes_are_coloured(self):
        self.assertIn('<span class="up">+2.14%</span>', self.page)
        self.assertIn('<span class="up">+23 bp</span>', self.page)
        self.assertIn('<span class="down">-4.83%</span>', self.page)
        self.assertIn('<span class="down">−7.03%</span>', self.page)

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
        text = REPORT.replace(
            "## World markets",
            "## The week in two minutes\n\n- **Markets:** OMXS30 +2.14%.\n\n## World markets",
        ) + "\n## XYZ.ST\n\nText\n"
        page = render_html(text)
        self.assertIn('<section class="lead"><h2>The week in two minutes</h2>', page)
        self.assertLess(page.index('class="lead"'), page.index('class="overview"'))
        self.assertIn('<a href="#stock-abc-st">ABC.ST</a> <a href="#stock-xyz-st">XYZ.ST</a>', page)

    def test_no_jump_bar_for_a_single_stock(self):
        self.assertNotIn('class="jump"', render_html(REPORT))


class FileTests(unittest.TestCase):
    def test_writes_next_to_the_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "weekly_close_2026-12-04.md"
            report.write_text(REPORT, encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main([str(report)]), 0)
            html_path = report.with_suffix(".html")
            self.assertTrue(html_path.exists())
            self.assertEqual(write_html_report(report), html_path)
            self.assertIn(str(html_path), out.getvalue())


if __name__ == "__main__":
    unittest.main()
