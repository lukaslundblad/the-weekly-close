"""The teaser email: rendered from the report's data, phone-sized, linking to the web edition."""
import shutil
import tempfile
import unittest
from email import message_from_bytes
from pathlib import Path
from unittest.mock import MagicMock

from report_fixture import TICKERS, offline_report, seed_seen_news

from weekly_close.email_delivery import (
    EmailConfigError,
    EmailSettings,
    build_report_email,
    edition_url,
    web_url_from_env,
)
from weekly_close.report.builder import generate_weekly_report
from weekly_close.report.model import Event, OverviewRow, StockSnapshot, WeeklyReport
from weekly_close.report.render import plain_text, render_email_html, render_email_text

SETTINGS = EmailSettings(user="sender@example.com", password="secret", recipients=("a@example.com",))
GMAIL_CLIP_BYTES = 102 * 1024


def _report() -> WeeklyReport:
    return WeeklyReport(
        generated="2026-12-06 07:30:00",
        week=49,
        week_year=2026,
        prices_as_of="2026-12-04",
        week_summary=["**Markets this week:** OMXS30 +2.14%, S&P 500 -0.50%.", "A <b>tag</b> stays text."],
        overview=[
            OverviewRow("ABC.ST", 101.5, "SEK", 0.0214, -0.10),
            OverviewRow("XYZ", 20.0, "USD", None, 0.05),
        ],
        overview_missing=["NOPE.ST"],
        coming_up=[Event(f"2026-12-{day:02d}", "ABC.ST", "reports results") for day in range(7, 15)],
    )


class WebUrlTests(unittest.TestCase):
    def test_unset_is_none(self):
        self.assertIsNone(web_url_from_env({}))
        self.assertIsNone(web_url_from_env({"WEEKLY_CLOSE_WEB_URL": "  "}))

    def test_address_is_checked(self):
        self.assertEqual(web_url_from_env({"WEEKLY_CLOSE_WEB_URL": "https://x.pages.dev/"}), "https://x.pages.dev/")
        with self.assertRaises(EmailConfigError):
            web_url_from_env({"WEEKLY_CLOSE_WEB_URL": "x.pages.dev"})

    def test_edition_url_is_the_week_folder(self):
        self.assertEqual(edition_url("https://x.pages.dev/", _report()), "https://x.pages.dev/2026-49/")
        self.assertEqual(edition_url("https://a.b/site", _report()), "https://a.b/site/2026-49/")


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.html = render_email_html(_report(), "https://x.pages.dev/2026-49/")

    def test_accessible_phone_layout(self):
        self.assertTrue(self.html.startswith("<!DOCTYPE html>"))
        self.assertIn('<html lang="en">', self.html)
        self.assertIn('name="viewport"', self.html)
        self.assertIn('<meta name="color-scheme" content="light dark">', self.html)
        self.assertIn("max-width:600px", self.html)
        # Every layout table is marked as such for screen readers.
        self.assertEqual(self.html.count("<table "), self.html.count('role="presentation"'))
        self.assertNotIn("<img", self.html)
        self.assertNotIn("<script", self.html)

    def test_link_to_the_edition_with_descriptive_text(self):
        self.assertEqual(self.html.count('href="https://x.pages.dev/2026-49/"'), 2)
        self.assertIn("Read the full edition for week 49", self.html)
        self.assertNotIn("attached", self.html)

    def test_changes_are_coloured_inline_and_keep_their_sign(self):
        self.assertIn('style="color:#1F5FA8;font-weight:600">+2.14%</span>', self.html)
        self.assertIn('style="color:#B4530A;font-weight:600">-0.50%</span>', self.html)
        self.assertIn('style="color:#B4530A;font-weight:600">-10.00%</span>', self.html)
        self.assertIn("<strong>Markets this week:</strong>", self.html)

    def test_raw_html_in_text_is_escaped(self):
        self.assertIn("&lt;b&gt;tag&lt;/b&gt;", self.html)

    def test_table_has_four_columns_and_currencies_are_named(self):
        self.assertIn("ABC.ST</td>", self.html)
        self.assertIn(">101.50</td>", self.html)
        self.assertIn("(SEK, USD)", self.html)
        self.assertIn("No price data: NOPE.ST.", self.html)

    def test_signals_and_company_names(self):
        report = _report()
        report.week_summary = ["**Best and worst week:** ABC.ST +2.14%, XYZ -0.50%."]
        report.stocks = [
            StockSnapshot("ABC.ST", name="Abc AB", signals=["At a 52-week high.", "Rose <b>5%</b>."]), StockSnapshot("XYZ"),
            StockSnapshot("GONE.ST", error="no_prices", signals=["Old."]),
        ]
        html, text = render_email_html(report), render_email_text(report)
        self.assertIn("<strong>Abc AB</strong><br>At a 52-week high.<br>Rose &lt;b&gt;5%&lt;/b&gt;.</p>", html)
        self.assertIn("SIGNALS THIS WEEK\n\n- Abc AB: At a 52-week high.\n- Abc AB: Rose", text)
        self.assertNotIn("Old.", html)
        self.assertNotIn("ABC.ST", html)
        self.assertIn("- Abc AB: +2.14%, -10.00%, 101.50 SEK", text)
        self.assertNotIn("Signals this week", self.html)

    def test_the_next_results_when_nothing_is_near(self):
        report = _report()
        report.coming_up = []
        report.stocks = [StockSnapshot("ABC.ST", name="Abc AB", earnings=["Next report: 2027-01-27"])]
        for text in (render_email_html(report), render_email_text(report)):
            self.assertIn("Nothing in the next 14 days. The next results after that:", text)
            self.assertIn("Abc AB reports results", text)

    def test_coming_up_is_capped(self):
        self.assertEqual(self.html.count("reports results"), 5)

    def test_preheader_is_the_first_summary_line(self):
        self.assertIn(">Markets this week: OMXS30 +2.14%, S&amp;P 500 -0.50%.</div>", self.html)

    def test_without_a_web_edition_the_report_is_attached(self):
        html = render_email_html(_report())
        self.assertNotIn("href=", html)
        self.assertIn("The full report is attached.", html)

    def test_plain_text_version(self):
        text = render_email_text(_report(), "https://x.pages.dev/2026-49/")
        self.assertIn("Read the full edition: https://x.pages.dev/2026-49/", text)
        self.assertIn("- Markets this week: OMXS30 +2.14%", text)
        self.assertIn("- ABC.ST: +2.14%, -10.00%, 101.50 SEK", text)
        self.assertNotIn("**", text)

    def test_plain_text_links(self):
        self.assertEqual(plain_text("**See** [this](https://a.b/c)"), "See this (https://a.b/c)")


class MessageTests(unittest.TestCase):
    """End to end: the offline fixture report, sent as a teaser."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        seed_seen_news(cls.tmp)
        with offline_report(cls.tmp):
            cls.report = Path(generate_weekly_report(MagicMock(), list(TICKERS), include_outlook=True))
        graphs = Path(cls.tmp) / "graphs"
        graphs.mkdir(exist_ok=True)
        (graphs / "SWEC-B.ST_last_30d.png").write_bytes(b"\x89PNG fake")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def parts(self, message):
        return [part.get_content_type() for part in message.walk()]

    def test_with_a_web_edition_nothing_is_attached(self):
        message = build_report_email(self.report, SETTINGS, "https://x.pages.dev")
        self.assertEqual(self.parts(message), ["multipart/alternative", "text/plain", "text/html"])
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn('href="https://x.pages.dev/2026-49/"', html)
        self.assertIn("Sweco AB", html)
        self.assertLess(len(html.encode("utf-8")), GMAIL_CLIP_BYTES)

    def test_without_a_web_edition_the_report_and_charts_are_attached(self):
        message = build_report_email(self.report, SETTINGS)
        names = [part.get_filename() for part in message.iter_attachments()]
        self.assertEqual(names, [self.report.name, "SWEC-B.ST_last_30d.png"])
        self.assertIn("text/html", self.parts(message))

    def test_the_json_file_can_be_given(self):
        message = build_report_email(self.report.with_suffix(".json"), SETTINGS, "https://x.pages.dev")
        self.assertIn("week 49", message["Subject"])
        parsed = message_from_bytes(bytes(message))
        self.assertTrue(parsed.is_multipart())


if __name__ == "__main__":
    unittest.main()
