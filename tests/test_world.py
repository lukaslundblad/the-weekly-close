import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

import pandas as pd

from weekly_close.report.model import WeeklyReport
from weekly_close.report.render import render_markdown
from weekly_close.world import (
    Market,
    biggest_weekly_moves,
    fetch_world_markets,
    summarize_market,
    world_snapshot,
)


def build_world_section(closes, markets):
    """The world-markets part of a rendered report."""
    report = WeeklyReport(generated="2026-12-06 07:30:00", week=49, week_year=2026, prices_as_of="2026-12-04")
    report.world = world_snapshot(closes, markets)
    text = render_markdown(report)
    return text[text.index("## World markets"):text.index("## Index summary")]

INDEX = Market("Test index", "^TEST")
YIELD = Market("Test yield", "^TY", change="points", unit="%")


def _closes(values):
    return pd.Series(values, index=pd.date_range("2026-06-01", periods=len(values), freq="B"))


def _calm_series(n=120, start=100.0, step=0.005):
    """Alternating +-0.5% days: a typical daily move of about 0.5%."""
    values = [start]
    for i in range(n - 1):
        values.append(values[-1] * (1 + (step if i % 2 == 0 else -step)))
    return values


class SummarizeMarketTests(unittest.TestCase):
    def test_changes_and_ratios(self):
        values = _calm_series()
        values.append(values[-1] * 1.04)  # a 4% day, about 8x the typical move
        move = summarize_market(INDEX, _closes(values))

        self.assertAlmostEqual(move.day, 0.04)
        self.assertGreater(move.day_ratio, 2.5)
        self.assertEqual(move.as_of, _closes(values).index[-1].date().isoformat())

    def test_calm_market_is_not_flagged(self):
        move = summarize_market(INDEX, _closes(_calm_series()))
        self.assertLess(move.day_ratio, 2.5)

    def test_yield_changes_are_in_points(self):
        values = [4.0 + 0.01 * (i % 2) for i in range(60)] + [4.30]
        move = summarize_market(YIELD, _closes(values))
        self.assertAlmostEqual(move.day, 4.30 - 4.01, places=6)

    def test_short_history_has_no_ratio(self):
        move = summarize_market(INDEX, _closes([100.0, 101.0, 102.0]))
        self.assertAlmostEqual(move.day, 102 / 101 - 1)
        self.assertIsNone(move.day_ratio)
        self.assertIsNone(move.week)


class BuildWorldSectionTests(unittest.TestCase):
    def test_table_flags_and_missing_markets(self):
        calm = _calm_series()
        jump = calm[:-1] + [calm[-2] * 1.05]
        section = build_world_section(
            {"^TEST": _closes(jump), "^TY": _closes([4.0 + 0.01 * (i % 2) for i in range(60)])},
            markets=(INDEX, YIELD, Market("Missing", "^NONE")),
        )
        self.assertIn("## World markets", section)
        self.assertIn("| Test index |", section)
        self.assertIn("+5.00%", section)
        self.assertIn("**Large 1-day move (", section)
        self.assertIn("| Test yield | 4.01% |", section)
        self.assertIn("bp", section)
        self.assertIn("No data: Missing.", section)
        self.assertIn("Biggest moves this week", section)

    def test_no_data(self):
        section = build_world_section({}, markets=(INDEX,))
        self.assertIn("unavailable", section)

    def test_biggest_weekly_moves_ranks_by_ratio(self):
        calm = _calm_series()
        moves = [
            summarize_market(Market("Calm", "A"), _closes(calm)),
            summarize_market(Market("Jump", "B"), _closes(calm[:-1] + [calm[-2] * 1.06])),
        ]
        self.assertEqual([m.market.name for m in biggest_weekly_moves(moves, count=1)], ["Jump"])

    def test_download_failure_never_raises(self):
        with patch("weekly_close.world.yf.download", side_effect=RuntimeError("offline")), \
                redirect_stderr(io.StringIO()):
            world = fetch_world_markets()
        self.assertEqual(world.moves, [])


if __name__ == "__main__":
    unittest.main()
