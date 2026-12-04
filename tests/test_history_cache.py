import unittest
from unittest.mock import patch

import pandas as pd

from weekly_close import market_data
from weekly_close.market_data import clear_history_cache, fetch_history


def frame(value: float) -> pd.DataFrame:
    return pd.DataFrame({"Close": [value]})


class HistoryCacheTests(unittest.TestCase):
    def setUp(self):
        clear_history_cache()
        self.addCleanup(clear_history_cache)

    @patch("weekly_close.market_data._fetch_history_uncached")
    def test_same_request_is_fetched_once(self, fetch):
        fetch.return_value = frame(1.0)
        first = fetch_history("ABC.ST", period="180d")
        second = fetch_history("abc.st", period="180d")
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(second["Close"].iloc[0], 1.0)
        # Callers get their own copy.
        first.loc[0, "Close"] = 99.0
        self.assertEqual(fetch_history("ABC.ST", period="180d")["Close"].iloc[0], 1.0)

    @patch("weekly_close.market_data._fetch_history_uncached")
    def test_different_periods_are_separate(self, fetch):
        fetch.return_value = frame(1.0)
        fetch_history("ABC.ST", period="180d")
        fetch_history("ABC.ST", period="5d")
        self.assertEqual(fetch.call_count, 2)

    @patch("weekly_close.market_data._fetch_history_uncached")
    def test_failures_are_not_cached(self, fetch):
        fetch.side_effect = [None, frame(2.0)]
        self.assertIsNone(fetch_history("ABC.ST"))
        self.assertEqual(fetch_history("ABC.ST")["Close"].iloc[0], 2.0)

    @patch("weekly_close.market_data._fetch_history_uncached")
    def test_entries_expire(self, fetch):
        fetch.side_effect = [frame(1.0), frame(2.0)]
        with patch.object(market_data.time, "monotonic", side_effect=[0.0, 10_000.0, 10_000.0]):
            fetch_history("ABC.ST")
            self.assertEqual(fetch_history("ABC.ST")["Close"].iloc[0], 2.0)


if __name__ == "__main__":
    unittest.main()
