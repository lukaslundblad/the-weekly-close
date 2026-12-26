"""How spread out the positions on the private holdings page are."""
import math
import unittest

import pandas as pd

from weekly_close.holdings import Holding, portfolio
from weekly_close.report.model import OverviewRow, WeeklyReport
from weekly_close.report.render import render_holdings
from weekly_close.report.spread import spread_from, spread_lines

DAYS = [day.date().isoformat() for day in pd.bdate_range("2026-06-01", periods=120)]


def wave(sign=1.0, period=5.0):
    return [100 * (1 + sign * 0.05 * math.sin(day / period)) for day in range(len(DAYS))]


def series(values):
    return pd.Series(values, index=DAYS)


class TestSpread(unittest.TestCase):
    def test_opposite_shares_balance_each_other(self):
        spread = spread_from({"Up": 500, "Down": 500}, {"Up": series(wave()), "Down": series(wave(-1))}, "SEK")
        self.assertLess(spread.swing, spread.single_swing / 5)
        self.assertEqual(spread_lines(spread)[-1], "No two of them move much alike.")

    def test_the_same_share_twice_spreads_nothing(self):
        spread = spread_from({"A": 750, "B": 250}, {"A": series(wave()), "B": series(wave())}, "SEK")
        self.assertAlmostEqual(spread.swing, spread.single_swing, places=6)
        lines = spread_lines(spread)
        self.assertEqual(lines[0], "A is the largest: 75% of the value in SEK.")
        self.assertIn("they mostly rise and fall together", lines[1])
        self.assertIn("A and B move much alike", lines[-1])

    def test_little_to_go_on(self):
        self.assertIsNone(spread_from({"A": 100}, {"A": series(wave())}, "SEK"))
        self.assertEqual(len(spread_lines(spread_from({"A": 100, "B": 50}, {"A": series(wave())}, "SEK"))), 1)
        flat = spread_from({"A": 100, "B": 50}, {"A": series([5.0] * 120), "B": series(wave())}, "SEK")
        self.assertIsNone(flat.pair)

    def test_the_page_counts_each_currency_by_itself(self):
        rows = [
            OverviewRow(ticker, 100.0, currency, 0.0, 0.0, DAYS, wave(period=period))
            for ticker, currency, period in (("A.ST", "SEK", 5), ("B.ST", "SEK", 9), ("C.OL", "NOK", 5))
        ]
        report = WeeklyReport("2026-12-27 07:30:00", 52, 2026, "2026-12-23", overview=rows)
        book = portfolio([Holding(row.ticker, 10, 90) for row in rows], report)
        self.assertEqual([spread.currency for spread in book.spreads], ["SEK"])
        self.assertIn("How spread out they are", render_holdings(report, book))


if __name__ == "__main__":
    unittest.main()
