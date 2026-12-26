import unittest
from datetime import date
from unittest.mock import MagicMock, patch

import pandas as pd

from weekly_close.estimates import fetch_estimates, fetch_forward_pe, forward_pe_from, latest_surprise_from, revisions_from
from weekly_close.report.render import revision_text, surprise_text

HISTORY = pd.DataFrame(
    {"epsActual": [1.50, 1.92, None], "epsEstimate": [1.40, 1.76, 1.80], "surprisePercent": [0.07, 0.09, None]},
    index=pd.to_datetime(["2026-07-17", "2026-10-23", "2027-01-28"]),
)
REVISIONS = pd.DataFrame(
    {"upLast7days": [0, 1], "upLast30days": [1, 3], "downLast30days": [0, 1], "downLast7Days": [0, 0]},
    index=["0q", "0y"],
)
TREND = pd.DataFrame(
    {"current": [1.8, 7.5], "7daysAgo": [1.8, 7.4], "30daysAgo": [1.7, 7.3], "60daysAgo": [1.7, 7.2],
     "90daysAgo": [1.7, 7.2]},
    index=["0q", "0y"],
)


class TestSurprise(unittest.TestCase):
    def test_newest_quarter_with_both_numbers(self):
        surprise = latest_surprise_from(HISTORY)
        self.assertEqual((surprise.quarter, surprise.actual, surprise.estimate), ("2026-10-23", 1.92, 1.76))
        self.assertAlmostEqual(surprise.surprise, 0.16 / 1.76)

    def test_negative_estimate_uses_its_size(self):
        history = pd.DataFrame({"epsActual": [-0.5], "epsEstimate": [-1.0]}, index=pd.to_datetime(["2026-10-01"]))
        self.assertAlmostEqual(latest_surprise_from(history).surprise, 0.5)

    def test_missing_data(self):
        self.assertIsNone(latest_surprise_from(None))
        self.assertIsNone(latest_surprise_from(pd.DataFrame({"other": [1]})))
        empty = pd.DataFrame({"epsActual": [None], "epsEstimate": [1.0]}, index=pd.to_datetime(["2026-10-01"]))
        self.assertIsNone(latest_surprise_from(empty))

    def test_wording(self):
        self.assertEqual(surprise_text(0.0909), "a 9.1% beat")
        self.assertEqual(surprise_text(-0.085), "an 8.5% miss")
        self.assertEqual(surprise_text(-0.031), "a 3.1% miss")
        self.assertEqual(surprise_text(0.001), "in line")
        self.assertEqual(surprise_text(None), "N/A")
        # An estimate near zero: the percentage says nothing.
        self.assertEqual(surprise_text(-8.08), "far below it")
        self.assertEqual(revision_text(-1.52), "sharply down")
        self.assertEqual(revision_text(0.0853), "+8.53%")


class TestRevisions(unittest.TestCase):
    def test_this_year_first(self):
        result = revisions_from(REVISIONS, TREND)
        self.assertEqual((result.period, result.up_30d, result.down_30d), ("this year", 3, 1))
        self.assertAlmostEqual(result.change_90d, 0.3 / 7.2)

    def test_falls_back_to_the_quarter(self):
        result = revisions_from(REVISIONS.loc[["0q"]], None)
        self.assertEqual((result.period, result.up_30d, result.down_30d, result.change_90d),
                         ("next quarter", 1, 0, None))

    def test_nothing(self):
        self.assertIsNone(revisions_from(None, None))
        other_periods = pd.DataFrame({"upLast30days": [2]}, index=["+1y"])
        self.assertIsNone(revisions_from(other_periods, None))


class TestFetch(unittest.TestCase):
    @patch("weekly_close.estimates.yahoo.ticker")
    def test_fetch(self, ticker_mock):
        handle = MagicMock()
        handle.earnings_history, handle.eps_revisions, handle.eps_trend = HISTORY, REVISIONS, TREND
        ticker_mock.return_value = handle
        result = fetch_estimates("TEST.ST")
        self.assertEqual(result.surprise.quarter, "2026-10-23")
        self.assertEqual(result.revisions.up_30d, 3)

    @patch("weekly_close.estimates.yahoo.ticker")
    def test_nothing_from_yahoo_is_none(self, ticker_mock):
        handle = MagicMock()
        handle.earnings_history = handle.eps_revisions = handle.eps_trend = pd.DataFrame()
        ticker_mock.return_value = handle
        self.assertIsNone(fetch_estimates("TEST.ST"))

    @patch("weekly_close.estimates.yahoo.ticker", side_effect=RuntimeError("down"))
    def test_never_raises(self, _ticker):
        with self.assertLogs("weekly_close.estimates", level="WARNING"):
            self.assertIsNone(fetch_estimates("TEST.ST"))


class TestForwardPE(unittest.TestCase):
    YEAR_END = date(2025, 12, 31)

    def table(self, this=10.0, following=20.0, analysts=5, currency="SEK"):
        return pd.DataFrame(
            {"avg": [this, following], "numberOfAnalysts": [analysts, analysts], "currency": [currency] * 2},
            index=["0y", "+1y"],
        )

    def pe(self, today, price=300.0, **table):
        return forward_pe_from(self.table(**table), price, "SEK", self.YEAR_END, today)

    def test_the_two_years_are_weighted_by_time_left(self):
        self.assertAlmostEqual(self.pe(date(2026, 12, 31)), 15.0)  # all of it falls in next year
        self.assertAlmostEqual(self.pe(date(2027, 1, 20)), 15.0)  # the year is over but not reported
        self.assertAlmostEqual(self.pe(date(2025, 12, 31)), 30.0)
        self.assertAlmostEqual(self.pe(date(2026, 7, 2)), 300 / 15, delta=0.1)

    def test_none_when_it_would_mislead(self):
        today = date(2026, 7, 2)
        self.assertIsNone(self.pe(today, analysts=1))
        self.assertIsNone(self.pe(today, currency="USD"))
        self.assertIsNone(self.pe(today, this=-30.0))
        self.assertIsNone(self.pe(today, following=float("nan")))
        self.assertIsNone(self.pe(today, price=None))
        self.assertIsNone(forward_pe_from(None, 300.0, "SEK", self.YEAR_END, today))
        self.assertIsNone(forward_pe_from(self.table(), 300.0, "SEK", None, today))

    def test_fetch_ignores_yahoos_own_number(self):
        info = {"forwardPE": 76.0, "currentPrice": 300.0, "currency": "SEK", "lastFiscalYearEnd": 1767139200}
        with patch("weekly_close.yahoo.yf.Ticker", return_value=MagicMock(earnings_estimate=self.table())):
            self.assertAlmostEqual(fetch_forward_pe("SAAB-B.ST", info, date(2026, 12, 31)), 15.0)
            self.assertIsNone(fetch_forward_pe("SAAB-B.ST", {"forwardPE": 76.0}))


if __name__ == "__main__":
    unittest.main()
