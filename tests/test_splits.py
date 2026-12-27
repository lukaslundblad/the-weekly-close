"""Share splits: found, worded, and taken into account in the signals, the holdings page and the dashboard."""
import unittest
from datetime import date

import pandas as pd

from weekly_close.holdings import Holding, portfolio, render_page
from weekly_close.report.model import Split, StockSnapshot, WeeklyReport
from weekly_close.report.scorecard import stock_signals
from weekly_close.report.splits import split_from, split_text
from weekly_close.web.dashboard import dashboard_data

TODAY = date(2027, 5, 9)
FOUR = Split("2027-05-05", 4.0)


def history(day: str, ratio: float) -> pd.DataFrame:
    days = pd.bdate_range("2027-01-04", "2027-05-07")
    frame = pd.DataFrame({"Close": 100.0, "Stock Splits": 0.0}, index=days)
    frame.loc[day, "Stock Splits"] = ratio
    return frame


def report(day: str, close: float, split: Split | None = None) -> WeeklyReport:
    stock = StockSnapshot("SAAB-B.ST", name="Saab AB", currency="SEK", last_close=close, split=split)
    return WeeklyReport(generated=f"{day} 07:30:00", week=18, week_year=2027, prices_as_of=day, stocks=[stock])


class TestSplits(unittest.TestCase):
    def test_found_in_the_price_history(self):
        self.assertEqual(split_from(history("2027-05-05", 4.0), TODAY), FOUR)
        self.assertIsNone(split_from(history("2027-01-05", 4.0), TODAY))  # long ago
        self.assertIsNone(split_from(history("2027-05-05", 1.034), TODAY))  # a spin-off
        self.assertIsNone(split_from(history("2027-05-05", 4.0)[["Close"]], TODAY))
        self.assertIsNone(split_from(None, TODAY))

    def test_words(self):
        self.assertEqual(split_text(FOUR), "Share split on 5 May: each old share became 4. "
                                           "Earlier prices are shown in the new shares.")
        self.assertTrue(split_text(Split("2027-05-05", 0.1)).startswith("Reverse split on 5 May: 10 old shares became one."))

    def test_a_signal_in_its_own_week_only(self):
        stock = StockSnapshot("SAAB-B.ST", last_close=190.0, split=FOUR)
        self.assertEqual(stock_signals(stock, "2027-05-07"), [split_text(FOUR)])
        self.assertEqual(stock_signals(stock, "2027-05-14"), [])

    def test_the_holdings_page_asks_for_the_new_number_of_shares(self):
        now = report("2027-05-14", 190.0, FOUR)
        page = render_page(now, portfolio([Holding("SAAB-B.ST", 10, 300.0)], now))
        self.assertIn("Check your number of shares", page)
        self.assertIn("Saab AB: Share split on 5 May", page)
        quiet = report("2027-05-14", 190.0)
        self.assertNotIn("Check your", render_page(quiet, portfolio([Holding("SAAB-B.ST", 10, 300.0)], quiet)))

    def test_the_dashboard_shows_no_crash(self):
        data = dashboard_data([
            ("2027-17", report("2027-04-30", 760.0)),
            ("2027-18", report("2027-05-07", 192.0, FOUR)),
            ("2027-19", report("2027-05-14", 194.0, FOUR)),
        ])
        self.assertEqual(data["stocks"]["SAAB-B.ST"]["values"]["last_close"], [190.0, 192.0, 194.0])


if __name__ == "__main__":
    unittest.main()
