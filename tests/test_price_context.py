import math
import unittest

import pandas as pd

from weekly_close.report.context import (
    price_context_lines,
    range_position,
    range_sentence,
    volume_ratio,
    volume_sentence,
)


class RangeTests(unittest.TestCase):
    def test_position(self):
        self.assertEqual(range_position(15, 10, 20), 0.5)
        self.assertEqual(range_position(25, 10, 20), 1.0)  # Clamped.
        self.assertIsNone(range_position(15, 20, 10))
        self.assertIsNone(range_position(None, 10, 20))
        self.assertIsNone(range_position(15, math.nan, 20))

    def test_sentences(self):
        self.assertEqual(range_sentence(20, 10, 20), "at its 52-week high")
        self.assertEqual(range_sentence(15, 10, 20), "25% below its 52-week high")
        self.assertEqual(range_sentence(10.5, 10, 20), "48% below its 52-week high, near the low of the range")
        self.assertEqual(range_sentence(19.5, 10, 20), "2% below its 52-week high, near the top of the range")
        self.assertIsNone(range_sentence(15, None, 20))


class VolumeTests(unittest.TestCase):
    def test_ratio_compares_this_week_with_the_weeks_before(self):
        volumes = [100] * 60 + [300] * 5
        self.assertAlmostEqual(volume_ratio(volumes), 3.0)

    def test_too_little_history(self):
        self.assertIsNone(volume_ratio([100] * 10))

    def test_sentences(self):
        self.assertEqual(volume_sentence([100] * 60 + [200] * 5), "Trading volume this week was 2.0x its usual level.")
        self.assertEqual(
            volume_sentence([100] * 60 + [50] * 5),
            "Trading volume this week was unusually low, 50% of its usual level.",
        )
        self.assertIsNone(volume_sentence([100] * 65))

    def test_missing_values_are_skipped(self):
        self.assertAlmostEqual(volume_ratio([100] * 60 + [None, math.nan] + [300] * 5), 3.0)


class LinesTests(unittest.TestCase):
    def test_lines_from_history_and_metrics(self):
        history = pd.DataFrame({"Close": [10.0] * 64 + [15.0], "Volume": [100] * 60 + [300] * 5})
        lines = price_context_lines(history, {"fifty_two_week_low": 10, "fifty_two_week_high": 20})
        self.assertEqual(
            lines,
            ["- The price is 25% below its 52-week high.", "- Trading volume this week was 3.0x its usual level."],
        )

    def test_nothing_known(self):
        self.assertEqual(price_context_lines(pd.DataFrame({"Close": [1.0]}), {}), [])
        self.assertEqual(price_context_lines(None, {}), [])


if __name__ == "__main__":
    unittest.main()
