import datetime
import unittest
from unittest.mock import patch

import pandas as pd

from weekly_close.company_data import fetch_earnings_calendar


class TestEarningsCalendar(unittest.TestCase):
    @patch("weekly_close.company_data.yf.Ticker")
    def test_dict_calendar_from_current_yfinance(self, ticker_mock):
        ticker_mock.return_value.calendar = {
            "Ex-Dividend Date": datetime.date(2026, 4, 23),
            "Earnings Date": [datetime.date(2027, 2, 11)],
            "Earnings High": 2.4,
            "Earnings Low": 2.3,
            "Earnings Average": 2.34,
        }
        records = fetch_earnings_calendar("SWEC-B.ST")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["Earnings Date"], "2027-02-11")
        self.assertEqual(records[0]["Ex-Dividend Date"], "2026-04-23")
        self.assertEqual(records[0]["Earnings Average"], 2.34)

    @patch("weekly_close.company_data.yf.Ticker")
    def test_earnings_date_range_is_joined(self, ticker_mock):
        ticker_mock.return_value.calendar = {
            "Earnings Date": [datetime.date(2027, 2, 11), datetime.date(2027, 2, 15)],
        }
        records = fetch_earnings_calendar("TEST.ST")
        self.assertEqual(records[0]["Earnings Date"], "2027-02-11 – 2027-02-15")

    @patch("weekly_close.company_data.yf.Ticker")
    def test_empty_or_missing_calendar(self, ticker_mock):
        ticker_mock.return_value.calendar = {}
        self.assertEqual(fetch_earnings_calendar("TEST.ST"), [])
        ticker_mock.return_value.calendar = None
        ticker_mock.return_value.get_calendar.return_value = None
        self.assertEqual(fetch_earnings_calendar("TEST.ST"), [])

    @patch("weekly_close.company_data.yf.Ticker")
    def test_dataframe_calendar_from_older_yfinance(self, ticker_mock):
        ticker_mock.return_value.calendar = pd.DataFrame({"Earnings Date": ["2027-02-11"]})
        records = fetch_earnings_calendar("TEST.ST")
        self.assertEqual(records[0]["Earnings Date"], "2027-02-11")


if __name__ == "__main__":
    unittest.main()
