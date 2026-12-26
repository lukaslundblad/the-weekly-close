import unittest
from types import MappingProxyType
from unittest.mock import MagicMock, patch

from weekly_close import yahoo
from weekly_close.company_data import fetch_basic_ownership_info, fetch_company_snapshot
from weekly_close.market_data import fetch_stock_metrics


class TestYahooRunCache(unittest.TestCase):
    @patch("weekly_close.yahoo.yf.Ticker")
    def test_info_is_fetched_once_per_symbol_within_a_run(self, ticker_mock):
        info_reads = MagicMock(return_value={"currency": "SEK", "longName": "Test AB"})
        type(ticker_mock.return_value).info = property(lambda _self: info_reads())

        with yahoo.run_cache():
            fetch_stock_metrics("TEST.ST")
            fetch_company_snapshot("TEST.ST")
            fetch_basic_ownership_info("TEST.ST")

        self.assertEqual(ticker_mock.call_count, 1)
        self.assertEqual(info_reads.call_count, 1)

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_nothing_is_kept_outside_a_run(self, ticker_mock):
        ticker_mock.return_value.info = {"currency": "SEK"}
        fetch_stock_metrics("TEST.ST")
        fetch_stock_metrics("TEST.ST")
        self.assertEqual(ticker_mock.call_count, 2)

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_cache_is_cleared_when_the_run_ends(self, ticker_mock):
        ticker_mock.return_value.info = {"currency": "SEK"}
        with yahoo.run_cache():
            yahoo.info("TEST.ST")
        with yahoo.run_cache():
            yahoo.info("TEST.ST")
        self.assertEqual(ticker_mock.call_count, 2)

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_failed_info_is_not_kept(self, ticker_mock):
        failing = MagicMock()
        type(failing).info = property(lambda _self: (_ for _ in ()).throw(RuntimeError("rate limited")))
        working = MagicMock(info={"currency": "SEK"})
        ticker_mock.side_effect = [failing, working]
        with yahoo.run_cache():
            self.assertEqual(yahoo.info("TEST.ST"), {})
            # The failed Ticker object is kept, so patch the second read directly.
            with patch.object(yahoo, "ticker", return_value=working):
                self.assertEqual(yahoo.info("TEST.ST"), {"currency": "SEK"})

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_the_price_chart_names_a_company_without_info(self, ticker_mock):
        ticker_mock.return_value.info = {}
        ticker_mock.return_value.get_history_metadata.return_value = MappingProxyType(
            {"longName": "Test AB (publ)", "tradingPeriods": []}  # yfinance's own type is a mapping, not a dict
        )
        self.assertEqual(fetch_company_snapshot("TEST.ST")["name"], "Test AB (publ)")
        ticker_mock.return_value.get_history_metadata.side_effect = RuntimeError("rate limited")
        self.assertIsNone(fetch_company_snapshot("TEST.ST")["name"])


if __name__ == "__main__":
    unittest.main()
