"""The past week's quarterly report in the weekly report."""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from weekly_close import results
from weekly_close.history import WeekRecord, StockRecord, announced_reports, save_week
from weekly_close.report.model import ComingReport, PressRelease, StockSnapshot
from weekly_close.report.results import weekly_text
from weekly_close.report.scorecard import stock_signals

DAY = date(2027, 1, 27)
SUNDAY = date(2027, 1, 31)
ANNOUNCED = ComingReport("2027-01-27", eps=3.01, eps_year_ago=3.06, revenue=39.3e9, revenue_year_ago=38.4e9)
STATEMENT = pd.DataFrame(
    [[39e9, 38.6e9], [3.2e9, 3.0e9]], index=["Total Revenue", "Operating Income"],
    columns=pd.to_datetime(["2026-12-31", "2026-09-30"]),
)
CLOSES = pd.Series([100.0, 96.0, 97.0], index=pd.to_datetime(["2027-01-26", "2027-01-27", "2027-01-29"]))


def release(title="Year-end report 2026", day="2027-01-27", financial=True):
    return PressRelease(title=title, day=day, link="", financial_report=financial)


class TestLatestResults(unittest.TestCase):
    def latest(self, announced=ANNOUNCED, coming=None, releases=(), statement=STATEMENT, today=SUNDAY, ticker="SECU-B.ST"):
        tables = {"quarterly_income_stmt": statement}
        with patch.object(results, "read_table", side_effect=lambda t, name: tables.get(name)), \
                patch.object(results, "fetch_closes", return_value=None), \
                patch("weekly_close.yahoo.info", return_value={"currency": "SEK"}):
            return results.latest_results(ticker, "Securitas", announced, coming, releases, CLOSES, today)

    def test_compares_with_the_estimates_saved_the_week_before(self):
        text = weekly_text(self.latest())
        self.assertEqual(
            text,
            "Reported on 27 Jan. Sales were 39.0B, in line with the 39.3B analysts expected. The share fell 4.0% that day.",
        )

    def test_a_press_release_gives_the_day_when_no_week_was_saved(self):
        found = self.latest(announced=None, releases=[release()])
        self.assertEqual((found.day, found.figures[0].expected), ("2027-01-27", None))

    def test_only_this_weeks_quarterly_reports(self):
        self.assertIsNone(self.latest(today=date(2027, 2, 7)))
        self.assertIsNone(self.latest(today=date(2027, 1, 24)))
        self.assertIsNone(self.latest(announced=None))
        self.assertIsNone(self.latest(announced=None, releases=[release("Annual Report 2026"), release("Order", financial=False)]))

    def test_a_day_that_passed_without_a_sign_of_a_report(self):
        old = STATEMENT.iloc[:, 1:]
        self.assertIsNone(self.latest(statement=old, coming=ComingReport("2027-02-03")))  # moved a week
        found = self.latest(statement=old, coming=ComingReport("2027-05-05"))
        self.assertEqual(
            weekly_text(found),
            "Reported on 27 Jan. Analysts expected sales of 39.3B and earnings per share of 3.01. The share fell 4.0% that day.",
        )

    def test_figures_with_nothing_to_compare_with_are_still_given(self):
        found = self.latest(announced=None, releases=[release()])
        self.assertIn("Sales: 39.0B. Operating profit: 3.2B. The share fell", weekly_text(found))

    def test_the_signal_replaces_the_one_on_the_release(self):
        stock = StockSnapshot("SECU-B.ST", press_releases=[release()], results="Reported on 27 Jan.")
        self.assertEqual(stock_signals(stock, "2027-01-29"), ["Reported on 27 Jan."])

    def test_estimates_survive_the_week(self):
        with tempfile.TemporaryDirectory() as folder:
            stocks = {"SECU-B.ST": StockRecord(coming_report=ANNOUNCED), "SAAB-B.ST": StockRecord()}
            save_week(WeekRecord(3, 2027, "2027-01-22", stocks), Path(folder))
            self.assertEqual(announced_reports("2027-04", Path(folder)), {"SECU-B.ST": ANNOUNCED})
            self.assertEqual(announced_reports("2027-03", Path(folder)), {})

    def test_next_report_never_raises(self):
        with patch.object(results, "report_day", side_effect=ValueError("odd")), self.assertLogs(results.log, "WARNING"):
            self.assertIsNone(results.fetch_next_report("X", SUNDAY))


if __name__ == "__main__":
    unittest.main()
