import unittest
from unittest.mock import patch
import pandas as pd
from weekly_close.market_data import (
    calculate_price_change,
    clear_history_cache,
    fetch_history,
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


class TestDownloadFallback(unittest.TestCase):
    def test_fallback_prices_have_plain_columns(self):
        """yf.download returns (field, ticker) columns unless told otherwise."""

        def download(symbol, multi_level_index=True, **_):
            data = pd.DataFrame({"Open": [10.0, 11.0], "Close": [10.0, 11.0]})
            if multi_level_index:
                data.columns = pd.MultiIndex.from_product([data.columns, [symbol]])
            return data

        clear_history_cache()
        self.addCleanup(clear_history_cache)
        with patch("weekly_close.market_data._try_history", return_value=None), \
                patch("weekly_close.market_data.yf.download", side_effect=download):
            performance = summarize_performance(fetch_history("EPI-B.ST"))
        self.assertAlmostEqual(performance["one_week"], 0.1)


class TestStockMetrics(unittest.TestCase):
    @patch("weekly_close.market_data.yf.Ticker")
    def test_dividend_yield_is_converted_to_a_fraction(self, ticker_mock):
        # yfinance reports dividendYield as a percent number: 0.31 means 0.31%.
        ticker_mock.return_value.info = {"dividendYield": 0.31, "currency": "USD"}
        metrics = fetch_stock_metrics("AAPL")
        self.assertAlmostEqual(metrics["dividend_yield"], 0.0031)

    @patch("weekly_close.market_data.yf.Ticker")
    def test_missing_dividend_yield_stays_none(self, ticker_mock):
        ticker_mock.return_value.info = {"currency": "SEK"}
        self.assertIsNone(fetch_stock_metrics("TEST.ST")["dividend_yield"])
