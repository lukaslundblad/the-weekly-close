"""Balance sheet and cash measures: Piotroski F-score, net debt / EBITDA, interest cover, FCF yield, dividend cover."""
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from weekly_close.fundamentals import (
    dividend_cover_from,
    fcf_yield_from,
    fetch_fundamentals,
    interest_cover_from,
    net_debt_to_ebitda_from,
    piotroski_from,
)
from weekly_close.report.formatting import format_f_score, format_net_debt, format_times
from weekly_close.report.model import Metrics

YEARS = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31")]


def statement(rows: dict[str, list]) -> pd.DataFrame:
    return pd.DataFrame(rows, index=YEARS).T


# A company improving on every count: all nine checks pass.
INCOME = statement({
    "Total Revenue": [1100.0, 1000.0],
    "Gross Profit": [450.0, 400.0],
    "Net Income": [90.0, 70.0],
    "EBIT": [130.0, 110.0],
    "EBITDA": [180.0, 160.0],
    "Interest Expense": [-10.0, -12.0],
})
BALANCE = statement({
    "Total Assets": [1000.0, 1000.0],
    "Long Term Debt": [200.0, 250.0],
    "Total Debt": [300.0, 350.0],
    "Cash And Cash Equivalents": [120.0, 100.0],
    "Current Assets": [500.0, 450.0],
    "Current Liabilities": [250.0, 250.0],
    "Ordinary Shares Number": [100.0, 100.0],
})
CASHFLOW = statement({
    "Operating Cash Flow": [150.0, 120.0],
    "Free Cash Flow": [100.0, 80.0],
    "Cash Dividends Paid": [-40.0, -35.0],
})


class TestPiotroski(unittest.TestCase):
    def test_all_checks_pass(self):
        self.assertEqual(piotroski_from(INCOME, BALANCE, CASHFLOW), (9, 9))

    def test_worsening_company_fails_checks(self):
        income = statement({
            "Total Revenue": [900.0, 1000.0], "Gross Profit": [300.0, 400.0], "Net Income": [-20.0, 70.0],
        })
        balance = statement({
            "Total Assets": [1000.0, 1000.0], "Long Term Debt": [300.0, 250.0],
            "Current Assets": [400.0, 450.0], "Current Liabilities": [250.0, 250.0],
            "Ordinary Shares Number": [120.0, 100.0],
        })
        cashflow = statement({"Operating Cash Flow": [-5.0, 120.0]})
        # Only "cash flow above profit" passes (-5 > -20).
        self.assertEqual(piotroski_from(income, balance, cashflow), (1, 9))

    def test_too_few_checks_give_no_score(self):
        income = statement({"Net Income": [90.0, 70.0]})
        balance = statement({"Total Assets": [1000.0, 1000.0]})
        self.assertEqual(piotroski_from(income, balance, None), (None, 2))

    def test_no_long_term_debt_counts_as_no_more_leverage(self):
        balance = BALANCE.drop(index="Long Term Debt")
        self.assertEqual(piotroski_from(INCOME, balance, CASHFLOW), (8, 8))


class TestDebtAndCash(unittest.TestCase):
    def test_net_debt_to_ebitda(self):
        self.assertAlmostEqual(net_debt_to_ebitda_from(BALANCE, INCOME), 1.0)  # (300 - 120) / 180
        rich = statement({"Total Debt": [50.0, 50.0], "Cash And Cash Equivalents": [200.0, 100.0]})
        self.assertLess(net_debt_to_ebitda_from(rich, INCOME), 0)
        self.assertIsNone(net_debt_to_ebitda_from(BALANCE, statement({"EBITDA": [-5.0, 1.0]})))

    def test_interest_cover(self):
        self.assertAlmostEqual(interest_cover_from(INCOME), 13.0)
        self.assertIsNone(interest_cover_from(INCOME.drop(index="Interest Expense")))

    def test_fcf_yield_and_dividend_cover(self):
        self.assertAlmostEqual(fcf_yield_from(CASHFLOW, 2000.0), 0.05)
        self.assertIsNone(fcf_yield_from(CASHFLOW, None))
        self.assertAlmostEqual(dividend_cover_from(CASHFLOW), 2.5)
        self.assertIsNone(dividend_cover_from(CASHFLOW.drop(index="Cash Dividends Paid")))


class TestFetch(unittest.TestCase):
    @patch("weekly_close.fundamentals.yahoo.info", return_value={"marketCap": 2000.0, "currency": "SEK"})
    @patch("weekly_close.fundamentals.yahoo.ticker")
    def test_fetch_includes_the_new_measures(self, ticker_mock, _info):
        handle = MagicMock()
        handle.income_stmt, handle.balance_sheet, handle.cashflow = INCOME, BALANCE, CASHFLOW
        handle.ttm_income_stmt = pd.DataFrame()
        ticker_mock.return_value = handle
        result = fetch_fundamentals("TEST.ST")
        self.assertEqual((result["f_score"], result["f_score_checks"]), (9, 9))
        self.assertAlmostEqual(result["net_debt_to_ebitda"], 1.0)
        self.assertAlmostEqual(result["interest_cover"], 13.0)
        self.assertAlmostEqual(result["fcf_yield"], 0.05)
        self.assertAlmostEqual(result["dividend_cover"], 2.5)

    @patch("weekly_close.fundamentals.yahoo.info",
           return_value={"marketCap": 2000.0, "currency": "SEK", "financialCurrency": "EUR"})
    @patch("weekly_close.fundamentals.yahoo.ticker")
    def test_no_fcf_yield_across_currencies(self, ticker_mock, _info):
        handle = MagicMock()
        handle.income_stmt, handle.balance_sheet, handle.cashflow = INCOME, BALANCE, CASHFLOW
        handle.ttm_income_stmt = pd.DataFrame()
        ticker_mock.return_value = handle
        result = fetch_fundamentals("TEST.ST")
        self.assertIsNone(result["fcf_yield"])
        self.assertAlmostEqual(result["dividend_cover"], 2.5)  # same-currency ratio still shown


class TestFormatting(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(format_times(4.25), "4.2x")
        self.assertEqual(format_times(None), "N/A")
        self.assertEqual(format_net_debt(1.84), "1.8")
        self.assertEqual(format_net_debt(-0.4), "net cash")
        self.assertEqual(format_net_debt(None), "N/A")
        self.assertEqual(format_f_score(Metrics(f_score=7, f_score_checks=9)), "7/9")
        self.assertEqual(format_f_score(Metrics(f_score=6, f_score_checks=8)), "6/8")
        self.assertEqual(format_f_score(Metrics()), "N/A")


if __name__ == "__main__":
    unittest.main()
