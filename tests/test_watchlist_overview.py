import unittest
from unittest.mock import patch

import pandas as pd

from weekly_close.report.builder import _heading_anchor, build_watchlist_overview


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
        overview = build_watchlist_overview(["DOWN.ST", "NODATA.ST", "FLAT.ST", "UP.ST"])
        rows = [line for line in overview.splitlines() if line.startswith("| [")]
        self.assertEqual([row.split("]")[0][3:] for row in rows], ["UP.ST", "FLAT.ST", "DOWN.ST"])
        self.assertIn("| [UP.ST](#upst) | 110.00 SEK | +10.00% |", overview)
        self.assertIn("No price data: NODATA.ST.", overview)

    def test_errors_count_as_missing(self, data_mock, _metrics):
        data_mock.side_effect = RuntimeError("yfinance changed again")
        overview = build_watchlist_overview(["UP.ST"])
        self.assertNotIn("| Stock |", overview)
        self.assertIn("No price data: UP.ST.", overview)

    def test_empty_watchlist(self, _data, _metrics):
        self.assertEqual(build_watchlist_overview([]), "")


class HeadingAnchorTests(unittest.TestCase):
    def test_github_style_anchors(self):
        self.assertEqual(_heading_anchor("BRAV.ST"), "bravst")
        self.assertEqual(_heading_anchor("VOLCAR-B.ST"), "volcar-bst")
        self.assertEqual(_heading_anchor("^OMX"), "omx")


if __name__ == "__main__":
    unittest.main()
