"""Company profile, ownership, insider and analyst data, with yfinance replaced."""
import unittest
from unittest.mock import MagicMock, PropertyMock, patch

import numpy as np
import pandas as pd

from weekly_close.company_data import (
    fetch_analyst_recommendations,
    fetch_basic_ownership_info,
    fetch_company_snapshot,
    fetch_insider_transactions,
)


def ticker_with(**attributes):
    ticker = MagicMock()
    for name, value in attributes.items():
        setattr(ticker, name, value)
    return ticker


class OwnershipTests(unittest.TestCase):
    @patch("weekly_close.company_data.yf.Ticker")
    def test_percentages_and_holders_text(self, ticker_class):
        ticker_class.return_value = ticker_with(
            info={"heldPercentInstitutions": 0.7375, "heldPercentInsiders": 0.02, "majorHolders": "Investor AB"}
        )
        info = fetch_basic_ownership_info("ABC")
        self.assertEqual(info["institutional_percent"], 0.7375)
        self.assertEqual(info["insider_percent"], 0.02)
        self.assertEqual(info["major_holders"], "Investor AB")

    @patch("weekly_close.company_data.yf.Ticker")
    def test_major_holders_shapes(self, ticker_class):
        cases = [
            ([("Fund A", "12.3%"), ("Fund B", 0.05)], "Fund A (12.3%), Fund B (0.05)"),
            ({"insiders": "2%", "institutions": "70%"}, "insiders: 2%, institutions: 70%"),
            (["Fund A", "Fund B"], "Fund A, Fund B"),
            ("   ", "N/A"),
            (None, "N/A"),
            ([], "N/A"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                ticker_class.return_value = ticker_with(info={"majorHolders": raw})
                self.assertEqual(fetch_basic_ownership_info("ABC")["major_holders"], expected)

    @patch("weekly_close.company_data.yf.Ticker")
    def test_info_failure_gives_empty_values(self, ticker_class):
        ticker = MagicMock()
        type(ticker).info = PropertyMock(side_effect=RuntimeError("404"))
        ticker_class.return_value = ticker
        info = fetch_basic_ownership_info("NOPE")
        self.assertIsNone(info["institutional_percent"])
        self.assertEqual(info["major_holders"], "N/A")


class SnapshotTests(unittest.TestCase):
    @patch("weekly_close.company_data.yf.Ticker")
    def test_fields_and_placeholders(self, ticker_class):
        ticker_class.return_value = ticker_with(
            info={"sector": "Industrials", "country": "Sweden", "fullTimeEmployees": 22000}
        )
        snapshot = fetch_company_snapshot("SWEC-B.ST")
        self.assertEqual(snapshot["sector"], "Industrials")
        self.assertEqual(snapshot["country"], "Sweden")
        self.assertEqual(snapshot["full_time_employees"], 22000)
        self.assertEqual(snapshot["industry"], "N/A")
        self.assertEqual(snapshot["website"], "N/A")


class RecordTests(unittest.TestCase):
    @patch("weekly_close.company_data.yf.Ticker")
    def test_insider_table_becomes_plain_records(self, ticker_class):
        table = pd.DataFrame(
            {"Insider": ["A. Person", "B. Person", "C. Person"], "Shares": np.array([100, 200, 300], dtype=np.int64)}
        )
        ticker_class.return_value = ticker_with(insider_transactions=table)
        records = fetch_insider_transactions("ABC", max_items=2)
        self.assertEqual(records, [{"Insider": "A. Person", "Shares": 100}, {"Insider": "B. Person", "Shares": 200}])
        # numpy numbers become plain Python numbers.
        self.assertIs(type(records[0]["Shares"]), int)

    @patch("weekly_close.company_data.yf.Ticker")
    def test_falls_back_to_the_getter(self, ticker_class):
        ticker = ticker_with(recommendations=None)
        ticker.get_recommendations.return_value = [{"period": "0m", "buy": 3}, "odd"]
        ticker_class.return_value = ticker
        self.assertEqual(
            fetch_analyst_recommendations("ABC"),
            [{"period": "0m", "buy": 3}, {"value": "odd"}],
        )

    @patch("weekly_close.company_data.yf.Ticker")
    def test_errors_give_an_empty_list(self, ticker_class):
        ticker = MagicMock()
        type(ticker).insider_transactions = PropertyMock(side_effect=RuntimeError("down"))
        ticker_class.return_value = ticker
        self.assertEqual(fetch_insider_transactions("ABC"), [])


if __name__ == "__main__":
    unittest.main()
