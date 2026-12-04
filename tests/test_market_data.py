import unittest
from unittest.mock import patch
import pandas as pd
from weekly_close.market_data import (
    calculate_price_change,
    fetch_stock_metrics,
    normalize_ticker,
    summarize_performance,
)


class TestDataFetcher(unittest.TestCase):
    def test_normalize_ticker_alias(self):
        self.assertEqual(normalize_ticker("BRAV-B.ST"), "BRAV.ST")
        self.assertEqual(normalize_ticker("pndora.st"), "PNDORA.CO")
        self.assertEqual(normalize_ticker("SOME.TICKER"), "SOME.TICKER")

    @patch("weekly_close.market_data.yf.Ticker")
    def test_fetch_stock_metrics_returns_empty_on_yfinance_error(self, ticker_mock):
        ticker_mock.side_effect = RuntimeError("404 Quote not found")
        self.assertEqual(fetch_stock_metrics("NOPE.ST"), {})

    def test_calculate_price_change(self):
        history = pd.DataFrame(
            {"Close": [100.0, 110.0, 115.0, 120.0, 130.0, 135.0]},
            index=pd.date_range("2026-01-01", periods=6, freq="D"),
        )
        self.assertAlmostEqual(calculate_price_change(history, 1), 0.038461538461538464)
        self.assertAlmostEqual(calculate_price_change(history, 5), 0.35)

    def test_summarize_performance_with_enough_history(self):
        history = pd.DataFrame(
            {"Close": [100.0, 105.0, 110.0, 115.0, 120.0, 125.0]},
            index=pd.date_range("2026-01-01", periods=6, freq="D"),
        )
        perf = summarize_performance(history)
        self.assertAlmostEqual(perf["today"], 0.041666666666666664)
        self.assertAlmostEqual(perf["one_week"], 0.25)
        self.assertAlmostEqual(perf["six_months"], 0.25)
