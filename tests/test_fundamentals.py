import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from weekly_close.fundamentals import (
    DEFAULT_TAX_RATE,
    ev_to_ebit_from,
    fetch_fundamentals,
    fetch_momentum,
    gross_profit_to_assets_from,
    invested_capital_from,
    momentum_12_1,
    operating_margins_from,
    roic_from,
    sales_values,
    statement_values,
    tax_rate_from,
)
from weekly_close.report.formatting import format_points

YEARS = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31"), pd.Timestamp("2023-12-31")]


def statement(rows: dict[str, list]) -> pd.DataFrame:
    """A yfinance-shaped statement: line names as index, newest year first."""
    return pd.DataFrame(rows, index=YEARS).T


INCOME = statement({
    "Total Revenue": [1000.0, 900.0, 800.0],
    "Gross Profit": [400.0, 350.0, 300.0],
    "Operating Income": [120.0, 90.0, 64.0],
    "EBIT": [125.0, 92.0, 66.0],
    "Pretax Income": [100.0, 80.0, 50.0],
    "Tax Provision": [22.0, 16.0, 10.0],
})
BALANCE = statement({
    "Total Assets": [2000.0, 1900.0, 1800.0],
    "Invested Capital": [800.0, 780.0, 760.0],
    "Total Debt": [300.0, 300.0, 300.0],
    "Stockholders Equity": [600.0, 550.0, 500.0],
    "Cash And Cash Equivalents": [100.0, 80.0, 60.0],
})


class TestStatementValues(unittest.TestCase):
    def test_newest_first_even_if_columns_are_not(self):
        reversed_income = INCOME[list(reversed(INCOME.columns))]
        self.assertEqual(statement_values(reversed_income, ("Total Revenue",)), [1000.0, 900.0, 800.0])

    def test_first_matching_name_and_missing_lines(self):
        self.assertEqual(statement_values(INCOME, ("Nope", "EBIT"))[0], 125.0)
        self.assertEqual(statement_values(INCOME, ("Nope",)), [])
        self.assertEqual(statement_values(None, ("EBIT",)), [])
        self.assertEqual(statement_values(pd.DataFrame(), ("EBIT",)), [])

    def test_sales_without_yahoos_total(self):
        self.assertEqual(sales_values(INCOME), [1000.0, 900.0, 800.0])
        novo = statement({"Operating Revenue": [729.4, 680.6, 608.6], "Gross Profit": [250.3, 245.9, None],
                          "Cost Of Revenue": [58.8, 44.5, 35.8]})
        self.assertEqual(sales_values(novo), [250.3 + 58.8, 245.9 + 44.5, None])
        self.assertEqual(sales_values(novo.loc[["Operating Revenue"]]), [729.4, 680.6, 608.6])
        novo.loc["Total Revenue"] = [309.0, None, None]
        self.assertEqual(sales_values(novo), [309.0, 245.9 + 44.5, None])
        self.assertEqual(sales_values(None), [])

    def test_nan_is_none(self):
        income = statement({"EBIT": [float("nan"), 92.0, 66.0]})
        self.assertEqual(statement_values(income, ("EBIT",)), [None, 92.0, 66.0])


class TestRatios(unittest.TestCase):
    def test_ev_to_ebit(self):
        self.assertAlmostEqual(ev_to_ebit_from(2500.0, 125.0), 20.0)
        # Meaningless for a loss or zero profit.
        self.assertIsNone(ev_to_ebit_from(2500.0, -10.0))
        self.assertIsNone(ev_to_ebit_from(2500.0, 0))
        self.assertIsNone(ev_to_ebit_from(None, 125.0))
        self.assertIsNone(ev_to_ebit_from(-5.0, 125.0))

    def test_gross_profit_to_assets(self):
        self.assertAlmostEqual(gross_profit_to_assets_from(INCOME, BALANCE), 0.2)
        self.assertIsNone(gross_profit_to_assets_from(statement({"EBIT": [1.0, 1.0, 1.0]}), BALANCE))
        self.assertIsNone(gross_profit_to_assets_from(INCOME, None))

    def test_tax_rate(self):
        self.assertAlmostEqual(tax_rate_from(INCOME), 0.22)
        loss = statement({"Pretax Income": [-10.0, 5.0, 5.0], "Tax Provision": [1.0, 1.0, 1.0]})
        self.assertEqual(tax_rate_from(loss), DEFAULT_TAX_RATE)
        refund = statement({"Pretax Income": [10.0, 5.0, 5.0], "Tax Provision": [-3.0, 1.0, 1.0]})
        self.assertEqual(tax_rate_from(refund), 0.0)
        self.assertEqual(tax_rate_from(None), DEFAULT_TAX_RATE)

    def test_invested_capital_prefers_yahoos_line(self):
        self.assertEqual(invested_capital_from(BALANCE), 800.0)
        without = BALANCE.drop(index="Invested Capital")
        self.assertEqual(invested_capital_from(without), 300.0 + 600.0 - 100.0)
        self.assertIsNone(invested_capital_from(BALANCE.drop(index=["Invested Capital", "Stockholders Equity"])))

    def test_roic(self):
        # EBIT 125 after 22% tax, over invested capital 800.
        self.assertAlmostEqual(roic_from(INCOME, BALANCE), 125.0 * 0.78 / 800.0)
        self.assertIsNone(roic_from(INCOME, None))
        self.assertIsNone(roic_from(None, BALANCE))

    def test_operating_margins_newest_first(self):
        margins = operating_margins_from(INCOME)
        self.assertEqual(len(margins), 3)
        self.assertAlmostEqual(margins[0], 0.12)
        self.assertAlmostEqual(margins[1], 0.10)
        self.assertAlmostEqual(margins[2], 0.08)

    def test_operating_margins_stop_at_a_gap(self):
        income = statement({"Total Revenue": [1000.0, None, 800.0], "Operating Income": [100.0, 90.0, 80.0]})
        self.assertEqual(operating_margins_from(income), [0.1])

    def test_no_margin_when_there_are_hardly_any_sales(self):
        income = statement({"Total Revenue": [0.02, 0.02, 0.02], "Operating Income": [-390.0, 90.0, 1.0]})
        self.assertEqual(operating_margins_from(income), [])

    def test_format_points(self):
        self.assertEqual(format_points(0.012), "+1.2 pp")
        self.assertEqual(format_points(-0.0143), "-1.4 pp")
        self.assertEqual(format_points(None), "N/A")


def closes(start: str, end: str, first: float, last: float) -> pd.DataFrame:
    index = pd.bdate_range(start, end)
    step = (last - first) / (len(index) - 1)
    return pd.DataFrame({"Close": [first + step * i for i in range(len(index))]}, index=index)


class TestMomentum(unittest.TestCase):
    def test_twelve_months_skipping_the_last(self):
        history = closes("2025-11-01", "2026-12-04", 100.0, 200.0)
        series = history["Close"]
        start = series[series.index <= "2025-12-04"].iloc[-1]
        end = series[series.index <= "2026-11-04"].iloc[-1]
        self.assertAlmostEqual(momentum_12_1(history), end / start - 1)

    def test_the_last_month_does_not_count(self):
        history = closes("2025-11-01", "2026-12-04", 100.0, 200.0)
        crashed = history.copy()
        crashed.iloc[-10:, 0] = 1.0
        self.assertAlmostEqual(momentum_12_1(history), momentum_12_1(crashed))

    def test_needs_a_full_year(self):
        self.assertIsNone(momentum_12_1(closes("2026-06-01", "2026-12-04", 100.0, 200.0)))
        self.assertIsNone(momentum_12_1(None))
        self.assertIsNone(momentum_12_1(pd.DataFrame({"Open": [1.0]})))

    def test_timezone_aware_index(self):
        history = closes("2025-11-01", "2026-12-04", 100.0, 200.0)
        aware = history.tz_localize("Europe/Stockholm")
        self.assertAlmostEqual(momentum_12_1(aware), momentum_12_1(history))

    @patch("weekly_close.fundamentals.fetch_history", side_effect=RuntimeError("boom"))
    def test_fetch_never_raises(self, _history):
        self.assertIsNone(fetch_momentum("TEST.ST"))


def fake_ticker(income=INCOME, balance=BALANCE, ttm=None):
    handle = MagicMock()
    handle.income_stmt = income
    handle.balance_sheet = balance
    handle.ttm_income_stmt = ttm if ttm is not None else pd.DataFrame()
    return handle


class TestFetchFundamentals(unittest.TestCase):
    @patch("weekly_close.fundamentals.yahoo.info", return_value={"enterpriseValue": 2500.0, "currency": "SEK"})
    @patch("weekly_close.fundamentals.yahoo.ticker")
    def test_all_measures(self, ticker_mock, _info):
        ticker_mock.return_value = fake_ticker()
        result = fetch_fundamentals("TEST.ST")
        self.assertAlmostEqual(result["ev_to_ebit"], 20.0)  # yearly EBIT without a TTM statement
        self.assertAlmostEqual(result["gross_profit_to_assets"], 0.2)
        self.assertAlmostEqual(result["operating_margin"], 0.12)
        self.assertAlmostEqual(result["operating_margin_change"], 0.02)
        self.assertIsNotNone(result["roic"])

    @patch("weekly_close.fundamentals.yahoo.info", return_value={"enterpriseValue": 2600.0, "currency": "SEK"})
    @patch("weekly_close.fundamentals.yahoo.ticker")
    def test_ev_to_ebit_prefers_the_last_twelve_months(self, ticker_mock, _info):
        ttm = pd.DataFrame({pd.Timestamp("2026-09-30"): [130.0]}, index=["EBIT"])
        ticker_mock.return_value = fake_ticker(ttm=ttm)
        self.assertAlmostEqual(fetch_fundamentals("TEST.ST")["ev_to_ebit"], 20.0)

    @patch(
        "weekly_close.fundamentals.yahoo.info",
        return_value={"enterpriseValue": 2500.0, "currency": "SEK", "financialCurrency": "EUR"},
    )
    @patch("weekly_close.fundamentals.yahoo.ticker")
    def test_no_ev_to_ebit_across_currencies(self, ticker_mock, _info):
        ticker_mock.return_value = fake_ticker()
        result = fetch_fundamentals("TEST.ST")
        self.assertIsNone(result["ev_to_ebit"])
        self.assertAlmostEqual(result["gross_profit_to_assets"], 0.2)  # same-currency ratios still shown

    def test_banks_and_insurers_get_nothing_built_on_cash_and_debt(self):
        for industry in ("Insurance - Property & Casualty", "Banks - Regional", "Asset Management", None):
            info = {"enterpriseValue": 2500.0, "marketCap": 3000.0, "currency": "SEK", "industry": industry}
            with self.subTest(industry=industry), \
                    patch("weekly_close.fundamentals.yahoo.ticker", return_value=fake_ticker()), \
                    patch("weekly_close.fundamentals.yahoo.info", return_value=info):
                result = fetch_fundamentals("TEST.ST")
                missing = result["ev_to_ebit"] is None and result["net_debt_to_ebitda"] is None
                self.assertEqual(missing, industry in ("Insurance - Property & Casualty", "Banks - Regional"))
                self.assertIsNotNone(result["roic"])

    @patch("weekly_close.fundamentals.yahoo.info", return_value={})
    @patch("weekly_close.fundamentals.yahoo.ticker")
    def test_empty_statements_give_nothing(self, ticker_mock, _info):
        ticker_mock.return_value = fake_ticker(income=pd.DataFrame(), balance=pd.DataFrame())
        self.assertEqual(set(fetch_fundamentals("TEST.ST").values()), {None})

    @patch("weekly_close.fundamentals.yahoo.info", return_value={})
    @patch("weekly_close.fundamentals.yahoo.ticker")
    def test_a_failing_statement_is_skipped(self, ticker_mock, _info):
        class Broken:
            income_stmt = INCOME
            ttm_income_stmt = pd.DataFrame()

            @property
            def balance_sheet(self):
                raise ValueError("404")

        ticker_mock.return_value = Broken()
        result = fetch_fundamentals("TEST.ST")
        self.assertIsNone(result["gross_profit_to_assets"])
        self.assertAlmostEqual(result["operating_margin"], 0.12)

    @patch("weekly_close.fundamentals.yahoo.ticker", side_effect=RuntimeError("down"))
    def test_never_raises(self, _ticker):
        self.assertEqual(set(fetch_fundamentals("TEST.ST").values()), {None})


if __name__ == "__main__":
    unittest.main()
