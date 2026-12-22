import unittest
from unittest.mock import patch

import pandas as pd

from weekly_close.report.summary import Move, week_summary_lines

INDEXES = [Move("OMXS30", 0.0214, 0.10), Move("S&P 500", 0.0311, 0.12)]
STOCKS = [
    Move("BTS-B.ST", 0.0827, 0.6673),
    Move("SWEC-B.ST", 0.0035, 0.1080),
    Move("VOLCAR-B.ST", -0.0695, -0.5432),
    Move("NOPE.ST", None, None),
]


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.lines = week_summary_lines(INDEXES, STOCKS, benchmark="OMXS30")
        self.text = "\n".join(self.lines)

    def test_markets(self):
        self.assertIn("**Markets this week:** OMXS30 +2.14%, S&P 500 +3.11%.", self.text)

    def test_watchlist_breadth_and_average(self):
        # (8.27 + 0.35 - 6.95) / 3 = 0.557%
        self.assertIn("2 of 3 stocks rose this week; the average move was +0.56%.", self.text)

    def test_best_and_worst(self):
        self.assertIn("**Best and worst week:** BTS-B.ST +8.27%, VOLCAR-B.ST -6.95%.", self.text)

    def test_against_the_benchmark(self):
        self.assertIn("**Against OMXS30:** 1 of your 3 stocks did better than OMXS30 this week.", self.text)

    def test_six_months(self):
        self.assertIn("BTS-B.ST leads at +66.73%; VOLCAR-B.ST trails at -54.32%.", self.text)

    def test_missing_data_is_named(self):
        self.assertIn("**No price data this week:** NOPE.ST.", self.text)

    def test_no_benchmark_line_without_benchmark(self):
        text = "\n".join(week_summary_lines(INDEXES, STOCKS))
        self.assertNotIn("Against", text)

    def test_all_and_none_wording(self):
        up = [Move("A", 0.05), Move("B", 0.04), Move("C", 0.03)]
        text = "\n".join(week_summary_lines([Move("OMXS30", 0.01)], up, benchmark="OMXS30"))
        self.assertIn("3 of 3 stocks rose", text)
        self.assertIn("all 3 of your stocks did better than OMXS30", text)
        text = "\n".join(week_summary_lines([Move("OMXS30", 0.10)], up, benchmark="OMXS30"))
        self.assertIn("none of your 3 stocks did better than OMXS30", text)

    def test_single_stock(self):
        text = "\n".join(week_summary_lines([], [Move("A", -0.01, 0.2)]))
        self.assertIn("0 of 1 stock rose", text)
        self.assertNotIn("Best and worst", text)
        self.assertNotIn("Over six months", text)
        text = "\n".join(week_summary_lines([Move("OMXS30", 0.02)], [Move("A", -0.01)], benchmark="OMXS30"))
        self.assertIn("your stock did not do better than OMXS30 this week.", text)

    def test_nothing_to_say(self):
        self.assertEqual(week_summary_lines([], []), [])


class BuilderTests(unittest.TestCase):
    def test_failing_indexes_keep_the_stock_lines(self):
        from weekly_close.report.builder import collect_week_summary

        with patch("weekly_close.report.builder._select_best_index_history", side_effect=RuntimeError("down")), \
                patch("weekly_close.report.builder.fetch_stock_data", return_value=None), \
                self.assertLogs("weekly_close.report.builder", level="WARNING"):
            self.assertEqual(collect_week_summary(["ABC"]), ["**No price data this week:** ABC."])

    def test_one_unreadable_stock_keeps_the_summary(self):
        from weekly_close.report.builder import collect_week_summary

        good = pd.DataFrame({"Close": [100.0] * 6 + [102.0]})

        def fetch(ticker, days):
            if ticker == "BAD":
                raise ValueError("The truth value of a Series is ambiguous.")
            return good

        with patch("weekly_close.report.builder._select_best_index_history", return_value=("^OMXS30", good)), \
                patch("weekly_close.report.builder.fetch_stock_data", side_effect=fetch), \
                self.assertLogs("weekly_close.report.builder", level="WARNING"):
            text = "\n".join(collect_week_summary(["GOOD", "BAD"]))
        self.assertIn("**Your watchlist:** 1 of 1 stock rose this week", text)
        self.assertIn("**No price data this week:** BAD.", text)


if __name__ == "__main__":
    unittest.main()
