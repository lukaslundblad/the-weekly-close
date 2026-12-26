"""The results-day email, with Yahoo, Cision and the mail server replaced."""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from weekly_close import results_day
from weekly_close.email_delivery import EmailSendError, EmailSettings
from weekly_close.news.cision import key_figures_from
from weekly_close.report.model import ComingReport
from weekly_close.report.results import Figure, Reaction, Results, against_expected, against_last_year, headline, results_text
from weekly_close.watchlist import Entry

DAY = date(2027, 1, 27)
EVE = date(2027, 1, 26)
SETTINGS = EmailSettings(user="me@example.com", password="x", recipients=("me@example.com",))
QUARTERS = ["2026-12-31", "2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31"]


def statement(quarters=QUARTERS, first=0):
    rows = {
        "Total Revenue": [39e9, 38.6e9, 37e9, 36e9, 38.4e9],
        "Operating Income": [3.2e9, 3.0e9, 2.7e9, 2.3e9, 2.9e9],
        "Net Income": [2.0e9, 2.1e9, 1.6e9, 1.6e9, 1.7e9],
    }
    columns = [pd.Timestamp(q) for q in quarters]
    return pd.DataFrame(list(rows.values()), index=list(rows), columns=columns).iloc[:, first:]


def history(last=True):
    frame = pd.DataFrame(
        {"epsActual": [2.94, 3.28, 3.31], "epsEstimate": [3.22, 3.45, 3.01]},
        index=[pd.Timestamp(q) for q in ("2026-06-30", "2026-09-30", "2026-12-31")],
    )
    return frame if last else frame.iloc[:2]


def closes(*pairs):
    return pd.DataFrame(
        {"Close": [value for _, value in pairs]},
        index=pd.DatetimeIndex([pd.Timestamp(day, tz="Europe/Stockholm") for day, _ in pairs]),
    )


ESTIMATES = {
    "earnings_estimate": pd.DataFrame({"avg": [3.01], "yearAgoEps": [3.06]}, index=["0q"]),
    "revenue_estimate": pd.DataFrame({"avg": [39.3e9], "yearAgoRevenue": [38.4e9]}, index=["0q"]),
}


class FakeYahoo:
    """Yahoo as it looks on one day: ``out`` says whether it has the new quarter."""

    def __init__(self, day=DAY, out=False):
        self.day, self.out = day, out
        self.prices = closes(("2027-01-25", 99.0), ("2027-01-26", 100.0), ("2027-01-27", 96.0))

    def ticker(self, symbol):
        index = closes(("2027-01-26", 3000.0), ("2027-01-27", 3009.0))
        return SimpleNamespace(
            calendar={"Earnings Date": [self.day]} if self.day else {},
            quarterly_income_stmt=statement(first=0 if self.out else 1),
            earnings_history=history(last=self.out),
            history=lambda **_: index if symbol.startswith("^") else self.prices,
            **ESTIMATES,
        )


class TestTheCompanysOwnFigures(unittest.TestCase):
    """Volvo Car's third quarter of 2026: analysts count -1.27 a share, the company wrote -1.63."""

    def setUp(self):
        self.statement = pd.DataFrame(
            {pd.Timestamp("2026-09-30"): [66.9e9, -4.84e9, -5.59e9, -4.82e9, -1.63]},
            index=["Total Revenue", "Operating Income", "Total Operating Income As Reported", "Net Income", "Basic EPS"],
        )
        self.history = pd.DataFrame({"epsActual": [-1.2718], "epsEstimate": [-0.14]}, index=[pd.Timestamp("2026-09-30")])

    def figures(self, **options):
        day = date(2026, 10, 23)
        found = results_day.figures_from(self.statement, self.history, ComingReport(day=day.isoformat()), day, **options)[1]
        return {figure.key: figure for figure in found}

    def test_both_ways_of_counting_are_given(self):
        found = self.figures()
        self.assertEqual((found["eps"].now, found["eps"].own, found["operating_profit"].now), (-1.2718, -1.63, -5.59e9))
        text = results_text(Results("VOLCAR-B.ST", "Volvo Car AB", "2026-10-23", figures=list(found.values())))
        self.assertTrue(text.startswith("Earnings per share were -1.27, below the -0.14 analysts expected. "
                                        "The company's own figure is -1.63"), text)

    def test_a_year_is_compared_with_the_same_row(self):
        self.statement[pd.Timestamp("2025-09-30")] = [86.4e9, 6.4e9, float("nan"), 5.2e9, 1.75]
        found = self.figures()["operating_profit"]
        self.assertEqual((found.now, found.year_ago), (-4.84e9, 6.4e9))

    def test_nothing_extra_when_they_agree_or_the_currency_differs(self):
        self.assertIsNone(self.figures(same_currency=False)["eps"].own)
        self.statement.loc["Basic EPS"] = -1.28
        self.assertIsNone(self.figures()["eps"].own)


class TestResultsDay(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.sent = []
        self.releases = []
        self.quoted = []
        info = {"longName": "Securitas AB (publ)", "currency": "SEK", "financialCurrency": "SEK"}
        for item in (
            patch.dict(os.environ, {"WEEKLY_CLOSE_STATE_PATH": str(self.folder / "seen_news.json")}),
            patch.object(results_day, "OUTPUT_DIR", self.folder),
            patch.object(results_day, "load_watchlist", return_value=[Entry("SECU-B.ST", "Securitas")]),
            patch.object(results_day, "fetch_company_press_releases", side_effect=lambda *a, **k: self.releases),
            patch.object(results_day, "fetch_company_page_releases", return_value=[]),
            patch.object(results_day, "fetch_yahoo_press_releases", return_value=[]),
            patch.object(results_day, "fetch_key_figures", side_effect=lambda url: self.quoted),
            patch("weekly_close.yahoo.info", return_value=info),
        ):
            item.start()
            self.addCleanup(item.stop)

    def run_on(self, today, yahoo, **kwargs):
        kwargs.setdefault("send", lambda message, settings: self.sent.append(message))
        with patch("weekly_close.yahoo.ticker", side_effect=yahoo.ticker):
            return results_day.run(today, SETTINGS, **kwargs)

    def text(self):
        return self.sent[-1].get_body(("plain",)).get_content()

    def test_one_email_when_the_numbers_are_out(self):
        self.assertEqual(self.run_on(EVE, FakeYahoo()), 0)
        self.assertEqual(self.run_on(DAY, FakeYahoo(out=True)), 1)
        self.assertEqual(self.sent[0]["Subject"], "Securitas has reported: the share moved -4.0%")
        text = self.text()
        self.assertIn("Earnings per share were 3.31, 10% above the 3.01 analysts expected.", text)
        self.assertIn("Sales were 39.0B, in line with the 39.3B analysts expected.", text)
        self.assertIn("Operating profit rose 10% from a year earlier.", text)
        self.assertIn("The share fell 4.0% that day, while the Stockholm index rose 0.3%.", text)
        self.assertIn("a year ago 3.06 (+8%)", text)
        html = self.sent[0].get_body(("html",)).get_content()
        self.assertIn(">Expected</th>", html)
        # The same evening, the next one, and when Yahoo has moved on to the next report.
        self.assertEqual(self.run_on(DAY, FakeYahoo(out=True)), 0)
        self.assertEqual(self.run_on(date(2027, 1, 28), FakeYahoo(out=True)), 0)
        self.assertEqual(self.run_on(date(2027, 1, 29), FakeYahoo(date(2027, 5, 5), out=True)), 0)
        state = results_day.load_state(results_day.results_state_path())
        self.assertEqual(state.expected["SECU-B.ST"].day, "2027-05-05")

    def test_the_last_quarter_is_not_taken_for_the_new_one(self):
        self.run_on(EVE, FakeYahoo())
        with self.assertLogs(results_day.log, "INFO"):
            self.assertEqual(self.run_on(DAY, FakeYahoo()), 0)
        # Yahoo gets the numbers two evenings later, after it moved on to the next date.
        self.assertEqual(self.run_on(date(2027, 1, 29), FakeYahoo(date(2027, 5, 5), out=True)), 1)
        self.assertIn("Sales were 39.0B, in line with the 39.3B", self.text())

    def test_the_press_release_is_enough(self):
        self.run_on(EVE, FakeYahoo())
        self.releases = [
            {"type": "FinancialReport", "title": "Date of the report", "link": "", "pubDate": "2027-01-20T07:00:00"},
            {"type": "FinancialReport", "title": "Year-end report <2026>", "pubDate": "2027-01-27T07:00:00+00:00",
             "link": "https://news.cision.com/securitas/r/year-end,c1"},
        ]
        self.quoted = ["Total sales MSEK 39 000 (38 422)"]
        self.assertEqual(self.run_on(DAY, FakeYahoo()), 1)
        text = self.text()
        self.assertIn("Analysts expected sales of 39.3B and earnings per share of 3.01.", text)
        self.assertIn("- Total sales MSEK 39 000 (38 422)", text)
        self.assertIn("Year-end report &lt;2026&gt;", self.sent[0].get_body(("html",)).get_content())
        self.assertEqual(self.run_on(date(2027, 1, 28), FakeYahoo(out=True)), 0)

    def test_a_release_from_the_evening_before_counts(self):
        self.run_on(EVE, FakeYahoo())
        self.releases = [{"type": "FinancialReport", "title": "Q4 2026", "link": "https://example.com/r",
                          "pubDate": "2027-01-26T18:00:00+00:00"}]
        self.quoted = ["Combined ratio 82.7% (83.1)"]
        self.assertEqual(self.run_on(DAY, FakeYahoo()), 1)

    def test_a_release_without_figures_waits_for_the_numbers(self):
        self.run_on(EVE, FakeYahoo())
        self.releases = [{"type": "FinancialReport", "title": "Year-end report", "link": "https://example.com/r",
                          "pubDate": "2027-01-27T07:00:00+00:00"}]
        self.assertEqual(self.run_on(DAY, FakeYahoo()), 0)
        self.assertEqual(self.run_on(date(2027, 1, 30), FakeYahoo()), 1)

    def test_no_numbers_for_a_week_is_given_up(self):
        self.run_on(EVE, FakeYahoo())
        self.assertEqual(self.run_on(date(2027, 2, 2), FakeYahoo()), 0)
        with self.assertLogs(results_day.log, "WARNING"):
            self.assertEqual(self.run_on(date(2027, 2, 3), FakeYahoo()), 0)
        self.assertEqual(self.run_on(date(2027, 2, 4), FakeYahoo(out=True)), 0)

    def test_a_moved_date_is_followed(self):
        self.run_on(EVE, FakeYahoo())
        later = date(2027, 2, 5)
        self.assertEqual(self.run_on(DAY, FakeYahoo(later)), 0)
        self.assertEqual(results_day.load_state(results_day.results_state_path()).expected["SECU-B.ST"].day, "2027-02-05")

    def test_yahoo_moving_on_early_does_not_lose_the_report(self):
        self.run_on(date(2027, 1, 25), FakeYahoo())
        self.run_on(EVE, FakeYahoo(date(2027, 5, 5)))
        self.assertEqual(self.run_on(DAY, FakeYahoo(date(2027, 5, 5), out=True)), 1)

    def test_the_first_run_can_be_on_the_day(self):
        self.assertEqual(self.run_on(DAY, FakeYahoo(out=True)), 1)

    def test_a_failed_email_is_tried_again(self):
        def fail(message, settings):
            raise EmailSendError("connecting", OSError("down"))

        self.run_on(EVE, FakeYahoo())
        with self.assertRaises(EmailSendError):
            self.run_on(DAY, FakeYahoo(out=True), send=fail)
        self.assertEqual(self.run_on(DAY, FakeYahoo(out=True)), 1)

    def test_dry_run_writes_the_email_and_remembers_nothing(self):
        with patch("builtins.print"):
            self.assertEqual(self.run_on(DAY, FakeYahoo(out=True), dry_run=True), 1)
        self.assertTrue((self.folder / "results_day.eml").is_file())
        self.assertFalse(results_day.results_state_path().exists())
        self.assertEqual(self.sent, [])

    def test_yahoo_down_is_a_failure(self):
        with self.assertRaisesRegex(results_day.ResultsError, "did not answer"):
            self.run_on(EVE, FakeYahoo(day=None))

    def test_a_damaged_state_counts_as_empty(self):
        path = results_day.results_state_path()
        for text in ("[1, 2", "[]", '{"version": 1, "expected": 3, "reported": {"A": 7}}',
                     '{"version": 1, "expected": {"SECU-B.ST": {"day": "soon"}, "B": 4}}'):
            path.write_text(text, encoding="utf-8")
            state = results_day.load_state(path)
            self.assertEqual((state.expected, state.reported), ({}, {}), text)
        path.write_text(json.dumps({"version": 1, "expected": {"A": {"day": "2027-01-27", "eps": "x"}}}), encoding="utf-8")
        self.assertIsNone(results_day.load_state(path).expected["A"].eps)

    def test_odd_tables_give_no_figures(self):
        expected = results_day.ComingReport("2027-01-27")
        for odd in (None, pd.DataFrame(), pd.DataFrame({"a": [1]}), pd.DataFrame({pd.Timestamp("2026-12-31"): ["x"]}, index=["Net Income"])):
            self.assertEqual(results_day.figures_from(odd, odd, expected, DAY)[1], [])


class TestReaction(unittest.TestCase):
    def test_american_reports_count_the_day_after(self):
        prices = closes(("2027-01-26", 100.0), ("2027-01-27", 101.0), ("2027-01-28", 110.0), ("2027-01-29", 90.0))["Close"]
        self.assertAlmostEqual(results_day.reaction_from(prices, None, DAY, after_close=True).change, 0.10)
        reaction = results_day.reaction_from(prices, prices, DAY, after_close=False)
        self.assertAlmostEqual(reaction.change, 0.01)
        self.assertAlmostEqual(reaction.index_change, 0.01)

    def test_no_close_yet(self):
        self.assertIsNone(results_day.reaction_from(closes(("2027-01-26", 100.0))["Close"], None, DAY, False))
        self.assertIsNone(results_day.reaction_from(None, None, DAY, False))


class TestWording(unittest.TestCase):
    def test_no_percentages_around_zero(self):
        self.assertEqual(
            against_expected(Figure("eps", "Earnings per share", -1.27, None, -0.14)),
            "Earnings per share were -1.27, below the -0.14 analysts expected.",
        )
        loss = Figure("net_profit", "Net profit", -5e9, 7e9)
        self.assertIsNone(loss.change)
        self.assertEqual(against_last_year(loss), "Net profit turned into a loss from a profit a year earlier.")
        self.assertIn("a smaller loss", against_last_year(Figure("net_profit", "Net profit", -1e9, -7e9)))
        self.assertIn("3.5 times", against_last_year(Figure("net_profit", "Net profit", 7e9, 2e9)))

    def test_investment_companies_get_a_reading_hint(self):
        text = results_text(Results("INVE-B.ST", "Investor", "2027-01-22", investment_company=True))
        self.assertIn("net asset value", text)

    def test_subject(self):
        one = Results("A", "Alfa", "2027-01-27", reaction=Reaction(0.012))
        self.assertEqual(headline([one] * 5), "Results: Alfa, Alfa, Alfa and 2 more")
        self.assertEqual(headline([Results("A", "Alfa", "2027-01-27")]), "Alfa has reported")


class TestKeyFigures(unittest.TestCase):
    def test_the_quarters_figures_as_written(self):
        page = """<nav><li>Total 5 (4)</li></nav><article><p><strong>July&ndash;September</strong></p><ul>
        <li>Total sales MSEK 38 566 (38 521)</li><li>Operating margin, 8.2 per&shy;cent (8.1)*</li><li>New office (Oslo)</li></ul>
        <p>January&ndash;September</p><ul><li>Total sales MSEK 112 620 (116 691)</li></ul></article>"""
        self.assertEqual(key_figures_from(page), ["Total sales MSEK 38 566 (38 521)", "Operating margin, 8.2 percent (8.1)"])

    def test_labels_that_start_with_the_quarter(self):
        page = "<ul><li>Q3 revenue was SEK 66.9 bn (SEK 86.4 bn in Q3 2025)</li><li>Q3 EBIT was SEK -3.7 bn (SEK 5.8 bn)</li></ul>"
        self.assertEqual(len(key_figures_from(page)), 2)


if __name__ == "__main__":
    unittest.main()
