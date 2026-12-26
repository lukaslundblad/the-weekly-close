import unittest
from datetime import date
from unittest.mock import patch
import pandas as pd
from weekly_close.market_data import (
    calculate_price_change,
    calculate_week_change,
    clear_history_cache,
    fetch_history,
    fetch_stock_metrics,
    normalize_history,
    normalize_ticker,
    six_month_closes,
    summarize_performance,
)
from weekly_close.report.risk import max_drawdown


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

    def test_one_week_in_a_week_with_holidays_counts_from_the_week_before(self):
        days = pd.DatetimeIndex(["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"])
        history = pd.DataFrame({"Close": [90.0, 95.0, 100.0, 101.0, 102.0, 110.0]}, index=days)
        # Closed on 24 and 25 December: on Sunday the week starts from Friday the 18th.
        self.assertAlmostEqual(calculate_week_change(history, date(2026, 12, 27)), 0.10)
        # On the Wednesday itself it is a week back, as on any weekday.
        self.assertAlmostEqual(calculate_week_change(history, date(2026, 12, 23)), 110 / 90 - 1)

    def test_one_week_the_monday_before_trading_starts_is_last_week(self):
        history = pd.DataFrame(
            {"Close": [100.0, 1.0, 1.0, 1.0, 1.0, 105.0]}, index=pd.bdate_range("2026-11-27", periods=6))
        self.assertAlmostEqual(calculate_week_change(history, date(2026, 12, 7)), 0.05)

    def test_summarize_performance_with_enough_history(self):
        history = pd.DataFrame(
            {"Close": [100.0, 105.0, 110.0, 115.0, 120.0, 125.0]},
            index=pd.bdate_range("2026-11-27", periods=6),
        )
        perf = summarize_performance(history)
        self.assertAlmostEqual(perf["today"], 0.041666666666666664)
        self.assertAlmostEqual(perf["one_week"], 0.25)
        self.assertAlmostEqual(perf["six_months"], 0.25)


class TestDownloadFallback(unittest.TestCase):
    def test_fallback_prices_have_plain_columns(self):
        """yf.download returns (field, ticker) columns; the report needs one plain column per field."""

        def download(symbol, **_):
            data = pd.DataFrame({"Open": [10.0, 11.0], "Close": [10.0, 11.0]})
            data.columns = pd.MultiIndex.from_product([data.columns, [symbol]])
            return data

        clear_history_cache()
        self.addCleanup(clear_history_cache)
        with patch("weekly_close.market_data._try_history", return_value=None), \
                patch("weekly_close.market_data.yf.download", side_effect=download):
            performance = summarize_performance(fetch_history("EPI-B.ST"))
        self.assertAlmostEqual(performance["one_week"], 0.1)


class TestSixMonths(unittest.TestCase):
    def test_six_month_figures_share_one_window(self):
        """A "180d" history is 180 trading days; an old crash in it is not part of "6 months"."""
        history = pd.DataFrame({"Close": [200.0] * 40 + [100.0] * 13 + [100.0 + day for day in range(127)]})
        closes = six_month_closes(history)
        self.assertEqual((len(closes), closes.iloc[0]), (127, 100.0))
        self.assertAlmostEqual(summarize_performance(history)["six_months"], closes.iloc[-1] / closes.iloc[0] - 1)
        self.assertEqual(max_drawdown(history), 0.0)


class TestNormalizeHistory(unittest.TestCase):
    def test_odd_values_become_missing(self):
        table = pd.DataFrame({"Close": ["10.5", None, "n/a", -1, 0, float("inf"), 11.0], "Volume": [0] * 7})
        history = normalize_history(table)
        self.assertEqual(history["Close"].dropna().tolist(), [10.5, 11.0])
        self.assertEqual(history["Volume"].tolist(), [0] * 7)

    def test_ticker_first_and_repeated_columns(self):
        table = pd.DataFrame([[1.0, 2.0]], columns=pd.MultiIndex.from_tuples([("A", "Open"), ("A", "Close")]))
        self.assertEqual(normalize_history(table)["Close"].tolist(), [2.0])
        table = pd.DataFrame([[1.0, 2.0]], columns=["Close", "Close"])
        self.assertEqual(normalize_history(table)["Close"].tolist(), [1.0])

    def test_unreadable_tables_are_no_data(self):
        for answer in (None, "error page", {}, pd.DataFrame(), pd.DataFrame({"Price": [1]}), pd.DataFrame({"Close": [None]})):
            self.assertIsNone(normalize_history(answer))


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
