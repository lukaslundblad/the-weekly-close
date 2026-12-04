import math
import unittest

import pandas as pd

from weekly_close.report.risk import annualized_volatility, max_drawdown


def frame(closes):
    return pd.DataFrame({"Close": closes}, index=pd.date_range("2026-01-01", periods=len(closes), freq="B"))


class RiskMetricTests(unittest.TestCase):
    def test_flat_price_has_no_volatility_or_drawdown(self):
        history = frame([100.0] * 30)
        self.assertEqual(annualized_volatility(history), 0.0)
        self.assertEqual(max_drawdown(history), 0.0)

    def test_volatility_scales_daily_swings_to_a_year(self):
        # Alternating +1% / -1% days.
        closes = [100.0]
        for i in range(40):
            closes.append(closes[-1] * (1.01 if i % 2 == 0 else 0.99))
        value = annualized_volatility(frame(closes))
        self.assertAlmostEqual(value, 0.01 * math.sqrt(252), delta=0.005)

    def test_drawdown_measures_from_the_running_high(self):
        closes = [100.0] * 10 + [120.0] + [90.0] * 10 + [130.0] * 5
        self.assertAlmostEqual(max_drawdown(frame(closes)), 90.0 / 120.0 - 1.0)

    def test_short_or_missing_history_gives_none(self):
        self.assertIsNone(annualized_volatility(None))
        self.assertIsNone(max_drawdown(frame([100.0] * 5)))
        self.assertIsNone(max_drawdown(pd.DataFrame({"Open": [1.0] * 30})))


if __name__ == "__main__":
    unittest.main()
