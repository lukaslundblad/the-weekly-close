import unittest
from unittest.mock import patch

import pandas as pd

from weekly_close.report.builder import collect_watchlist_overview
from weekly_close.report.formatting import heading_anchor


def _history(closes):
    return pd.DataFrame({"Close": closes}, index=pd.date_range("2026-06-01", periods=len(closes), freq="B"))


HISTORIES = {
    # 1-week change: UP +10%, DOWN -10%, FLAT 0%.
    "UP.ST": _history([100.0] * 10 + [110.0]),
    "DOWN.ST": _history([100.0] * 10 + [90.0]),
    "FLAT.ST": _history([50.0] * 11),
    "NODATA.ST": None,
}


@patch("weekly_close.report.builder.fetch_stock_metrics", return_value={"currency": "SEK"})
@patch("weekly_close.report.builder.fetch_stock_data", side_effect=lambda ticker, days: HISTORIES[ticker])
class WatchlistOverviewTests(unittest.TestCase):
    def test_sorted_by_week_with_missing_listed(self, _data, _metrics):
        rows, missing = collect_watchlist_overview(["DOWN.ST", "NODATA.ST", "FLAT.ST", "UP.ST"])
        self.assertEqual([row.ticker for row in rows], ["UP.ST", "FLAT.ST", "DOWN.ST"])
        self.assertEqual((rows[0].last, rows[0].currency), (110.0, "SEK"))
        self.assertAlmostEqual(rows[0].one_week, 0.10)
        self.assertEqual(missing, ["NODATA.ST"])

    def test_errors_count_as_missing(self, data_mock, _metrics):
        data_mock.side_effect = RuntimeError("yfinance changed again")
        self.assertEqual(collect_watchlist_overview(["UP.ST"]), ([], ["UP.ST"]))

    def test_empty_watchlist(self, _data, _metrics):
        self.assertEqual(collect_watchlist_overview([]), ([], []))


class HeadingAnchorTests(unittest.TestCase):
    def test_github_style_anchors(self):
        self.assertEqual(heading_anchor("BRAV.ST"), "bravst")
        self.assertEqual(heading_anchor("VOLCAR-B.ST"), "volcar-bst")
        self.assertEqual(heading_anchor("^OMX"), "omx")


if __name__ == "__main__":
    unittest.main()
