import unittest
from unittest.mock import patch

import pandas as pd

from weekly_close import beta
from weekly_close.report.dividends import table_yield
from weekly_close.report.model import Dividends, DividendYear, StockSnapshot


def prices(moves, times=1.0, tz=None):
    closes, price = [], 100.0
    for move in moves:
        price *= 1 + times * move
        closes.append(price)
    return pd.DataFrame({"Close": closes}, index=pd.date_range("2025-06-06", periods=len(moves), freq="W-FRI", tz=tz))


MOVES = [0.02, -0.01, 0.005, -0.03, 0.01] * 12


class TestBeta(unittest.TestCase):
    def test_moves_twice_as_much_as_the_index(self):
        self.assertAlmostEqual(beta.beta_from(prices(MOVES, 2.0, "Europe/Stockholm"), prices(MOVES)), 2.0)
        self.assertAlmostEqual(beta.beta_from(prices(MOVES, -0.5), prices(MOVES)), -0.5)

    def test_too_little_to_go_on(self):
        self.assertIsNone(beta.beta_from(prices(MOVES[:40]), prices(MOVES)))
        self.assertIsNone(beta.beta_from(prices(MOVES), prices([0.0] * 60)))
        self.assertIsNone(beta.beta_from(None, prices(MOVES)))

    def test_each_stock_meets_its_own_index(self):
        with patch.object(beta, "fetch_history", return_value=prices(MOVES)) as fetch:
            for ticker, index in (("SAAB-B.ST", "^OMX"), ("PROT.OL", "OSEBX.OL"), ("AAPL", "^GSPC")):
                self.assertAlmostEqual(beta.fetch_beta(ticker), 1.0)
                self.assertEqual(fetch.call_args.args[0], index)
            self.assertIsNone(beta.fetch_beta("BMW.DE"))
        with patch.object(beta, "fetch_history", return_value="odd"), self.assertLogs(beta.log, "WARNING"):
            self.assertIsNone(beta.fetch_beta("SAAB-B.ST"))


class TestDividendYield(unittest.TestCase):
    def test_fits_the_amount_in_the_row(self):
        stock = StockSnapshot("PROT.OL", last_close=550.0, dividends=Dividends(years=[DividendYear(2026, 22.0, 4)]))
        self.assertAlmostEqual(table_yield(stock), 0.04)
        self.assertIsNone(table_yield(StockSnapshot("X", last_close=550.0, dividends=Dividends())))


if __name__ == "__main__":
    unittest.main()
