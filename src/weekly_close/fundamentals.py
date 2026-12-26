"""Quality and value measures from yfinance's financial statements, plus 12-1 month momentum.

The research behind the choice: EV/EBIT led long-run comparisons of value
measures, gross profit to assets predicts returns about as well as
book-to-market, and 12-month momentum that skips the latest month is the
standard momentum measure. ROIC and the operating margin trend say whether
the business is good and getting better or worse. The balance sheet and cash
measures (Piotroski F-score, net debt to EBITDA, interest cover, free cash
flow yield, dividend cover) say whether it can carry its debt and pay its
dividend from cash.

The ``*_from`` functions are pure (statements in, a number out) so they can
be tested without the network. ``fetch_fundamentals`` reads the statements
through ``weekly_close.yahoo`` and never raises. Every value is a fraction or
a plain ratio, or ``None`` when a statement line is missing: banks, for
example, have no EBIT or gross profit in Yahoo's data.
"""
from __future__ import annotations

import logging
import math
from datetime import timedelta

import pandas as pd

from weekly_close import yahoo
from weekly_close.market_data import fetch_history, normalize_ticker

log = logging.getLogger(__name__)

# Statement line names as yfinance labels them; the first one present is used.
EBIT_ROWS = ("EBIT", "Operating Income")
OPERATING_INCOME_ROWS = ("Operating Income", "EBIT")
GROSS_PROFIT_ROWS = ("Gross Profit",)
COST_OF_SALES_ROWS = ("Cost Of Revenue", "Reconciled Cost Of Revenue")
PRETAX_ROWS = ("Pretax Income",)
TAX_ROWS = ("Tax Provision",)
ASSETS_ROWS = ("Total Assets",)
INVESTED_CAPITAL_ROWS = ("Invested Capital",)
DEBT_ROWS = ("Total Debt",)
EQUITY_ROWS = ("Stockholders Equity", "Common Stock Equity")
CASH_ROWS = ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")
NET_INCOME_ROWS = ("Net Income", "Net Income Common Stockholders")
OPERATING_CASH_ROWS = ("Operating Cash Flow", "Cash Flow From Continuing Operating Activities")
LONG_TERM_DEBT_ROWS = ("Long Term Debt", "Long Term Debt And Capital Lease Obligation")
CURRENT_ASSETS_ROWS = ("Current Assets",)
CURRENT_LIABILITIES_ROWS = ("Current Liabilities",)
SHARES_ROWS = ("Ordinary Shares Number", "Share Issued")
EBITDA_ROWS = ("EBITDA", "Normalized EBITDA")
INTEREST_ROWS = ("Interest Expense", "Interest Expense Non Operating")
FREE_CASH_FLOW_ROWS = ("Free Cash Flow",)
DIVIDENDS_PAID_ROWS = ("Cash Dividends Paid", "Common Stock Dividend Paid")

# Used when the effective tax rate can't be computed (a loss, or a missing
# line): the Swedish corporate tax rate, since the watchlist is mostly Swedish.
DEFAULT_TAX_RATE = 0.206
MAX_TAX_RATE = 0.5

# Price history for momentum: a little more than 13 months, in calendar days.
MOMENTUM_HISTORY_DAYS = 400


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def statement_values(statement: pd.DataFrame | None, names: tuple[str, ...]) -> list[float | None]:
    """One line of a statement, newest period first; empty if no name matches.

    yfinance statements have line names as the index and one column per
    period, newest first.
    """
    if statement is None or getattr(statement, "empty", True):
        return []
    columns = sorted(statement.columns, reverse=True) if _sortable(statement.columns) else list(statement.columns)
    for name in names:
        if name in statement.index:
            row = statement.loc[name]
            if isinstance(row, pd.DataFrame):  # duplicated line name: take the first
                row = row.iloc[0]
            values = [_number(row[column]) for column in columns]
            if any(value is not None for value in values):
                return values
    return []


def sales_values(statement: pd.DataFrame | None) -> list[float | None]:
    """Sales per period, newest first; empty when the statement has none.

    Yahoo's statements can lack "Total Revenue", and the "Operating Revenue"
    left in them can be a sum of overlapping parts: Novo Nordisk's was more
    than twice its sales. Gross profit plus cost of sales is the real total.
    """
    total = statement_values(statement, ("Total Revenue",))
    gross, cost = statement_values(statement, GROSS_PROFIT_ROWS), statement_values(statement, COST_OF_SALES_ROWS)
    if gross and cost:
        added = [g + c if g is not None and c is not None else None for g, c in zip(gross, cost, strict=True)]
        return [t if t is not None else a for t, a in zip(total, added, strict=True)] if total else added
    return total or statement_values(statement, ("Operating Revenue",))


def _sortable(columns) -> bool:
    try:
        sorted(columns)
    except TypeError:
        return False
    return True


def _latest(statement, names) -> float | None:
    values = statement_values(statement, names)
    return values[0] if values else None


def ev_to_ebit_from(enterprise_value, ebit) -> float | None:
    """Enterprise value over EBIT; None when EBIT is zero or negative (the ratio means nothing then)."""
    enterprise_value, ebit = _number(enterprise_value), _number(ebit)
    if enterprise_value is None or ebit is None or ebit <= 0 or enterprise_value <= 0:
        return None
    return enterprise_value / ebit


def gross_profit_to_assets_from(income: pd.DataFrame | None, balance: pd.DataFrame | None) -> float | None:
    """Latest yearly gross profit over total assets at the same year end."""
    gross_profit = _latest(income, GROSS_PROFIT_ROWS)
    assets = _latest(balance, ASSETS_ROWS)
    if gross_profit is None or not assets or assets <= 0:
        return None
    return gross_profit / assets


def tax_rate_from(income: pd.DataFrame | None) -> float:
    """The latest year's effective tax rate, kept between 0 and 50%; the default when unknown."""
    pretax = _latest(income, PRETAX_ROWS)
    tax = _latest(income, TAX_ROWS)
    if pretax is None or tax is None or pretax <= 0:
        return DEFAULT_TAX_RATE
    return min(max(tax / pretax, 0.0), MAX_TAX_RATE)


def invested_capital_from(balance: pd.DataFrame | None) -> float | None:
    """Yahoo's invested capital line, or debt plus equity minus cash."""
    invested = _latest(balance, INVESTED_CAPITAL_ROWS)
    if invested is not None:
        return invested
    debt = _latest(balance, DEBT_ROWS)
    equity = _latest(balance, EQUITY_ROWS)
    if equity is None:
        return None
    return (debt or 0.0) + equity - (_latest(balance, CASH_ROWS) or 0.0)


def roic_from(income: pd.DataFrame | None, balance: pd.DataFrame | None) -> float | None:
    """Return on invested capital: EBIT after tax over invested capital, latest year."""
    ebit = _latest(income, EBIT_ROWS)
    invested = invested_capital_from(balance)
    if ebit is None or invested is None or invested <= 0:
        return None
    return ebit * (1 - tax_rate_from(income)) / invested


# A loss of more than ten times the sales means there is hardly any business to have a margin on:
# Flat Capital, which invests in other companies, got -1,952,760%.
LEAST_MARGIN = -10.0


def operating_margins_from(income: pd.DataFrame | None) -> list[float]:
    """Yearly operating margins, newest first, for the years that have both lines."""
    operating = statement_values(income, OPERATING_INCOME_ROWS)
    revenue = sales_values(income)
    margins = []
    for profit, sales in zip(operating, revenue, strict=False):
        if profit is None or not sales or sales <= 0:
            break
        if profit / sales < LEAST_MARGIN:
            break
        margins.append(profit / sales)
    return margins


def _two_years(statement, names) -> tuple[float | None, float | None]:
    values = statement_values(statement, names)
    return (values[0] if values else None, values[1] if len(values) > 1 else None)


def _ratio(top: float | None, bottom: float | None) -> float | None:
    if top is None or not bottom:
        return None
    return top / bottom


def piotroski_from(
    income: pd.DataFrame | None, balance: pd.DataFrame | None, cashflow: pd.DataFrame | None
) -> tuple[int | None, int]:
    """Piotroski's F-score: (checks passed, checks that could be made), latest year against the one before.

    The nine yes/no checks: positive return on assets, positive operating cash
    flow, a higher return on assets, cash flow above profit, less long-term
    debt to assets, a higher current ratio, no new shares, a higher gross
    margin and a higher asset turnover. A check with a missing line is
    skipped; the score is None when fewer than ``PIOTROSKI_MIN_CHECKS`` can be made.
    """
    net_income, net_income_before = _two_years(income, NET_INCOME_ROWS)
    assets, assets_before = _two_years(balance, ASSETS_ROWS)
    cash_flow, _ = _two_years(cashflow, OPERATING_CASH_ROWS)
    debt, debt_before = _two_years(balance, LONG_TERM_DEBT_ROWS)
    current_assets, current_assets_before = _two_years(balance, CURRENT_ASSETS_ROWS)
    current_debt, current_debt_before = _two_years(balance, CURRENT_LIABILITIES_ROWS)
    shares, shares_before = _two_years(balance, SHARES_ROWS)
    gross, gross_before = _two_years(income, GROSS_PROFIT_ROWS)
    revenue, revenue_before = [*sales_values(income), None, None][:2]

    roa, roa_before = _ratio(net_income, assets), _ratio(net_income_before, assets_before)
    checks: list[bool | None] = [
        None if roa is None else roa > 0,
        None if cash_flow is None else cash_flow > 0,
        None if roa is None or roa_before is None else roa > roa_before,
        None if cash_flow is None or net_income is None else cash_flow > net_income,
    ]
    leverage = _ratio(debt if debt is not None else 0.0, assets) if assets else None
    leverage_before = _ratio(debt_before if debt_before is not None else 0.0, assets_before) if assets_before else None
    if debt is None and debt_before is None:
        leverage = leverage_before = None
    checks.append(None if leverage is None or leverage_before is None else leverage <= leverage_before)
    current, current_before = _ratio(current_assets, current_debt), _ratio(current_assets_before, current_debt_before)
    checks.append(None if current is None or current_before is None else current > current_before)
    checks.append(None if shares is None or shares_before is None else shares <= shares_before)
    margin, margin_before = _ratio(gross, revenue), _ratio(gross_before, revenue_before)
    checks.append(None if margin is None or margin_before is None else margin > margin_before)
    turnover, turnover_before = _ratio(revenue, assets), _ratio(revenue_before, assets_before)
    checks.append(None if turnover is None or turnover_before is None else turnover > turnover_before)

    made = [check for check in checks if check is not None]
    if len(made) < PIOTROSKI_MIN_CHECKS:
        return None, len(made)
    return sum(made), len(made)


# The F-score is shown only when at least this many of the nine checks can be made.
PIOTROSKI_MIN_CHECKS = 7


def net_debt_to_ebitda_from(balance: pd.DataFrame | None, income: pd.DataFrame | None) -> float | None:
    """(Total debt − cash) / EBITDA, latest year; negative means net cash. None when EBITDA ≤ 0."""
    ebitda = _latest(income, EBITDA_ROWS)
    debt = _latest(balance, DEBT_ROWS)
    if ebitda is None or ebitda <= 0 or debt is None:
        return None
    return (debt - (_latest(balance, CASH_ROWS) or 0.0)) / ebitda


def interest_cover_from(income: pd.DataFrame | None) -> float | None:
    """EBIT over interest expense, latest year; None without interest expense."""
    ebit = _latest(income, EBIT_ROWS)
    interest = _latest(income, INTEREST_ROWS)
    if ebit is None or not interest:
        return None
    return ebit / abs(interest)


def fcf_yield_from(cashflow: pd.DataFrame | None, market_cap) -> float | None:
    """Free cash flow over market value, latest year."""
    free_cash_flow = _latest(cashflow, FREE_CASH_FLOW_ROWS)
    market_cap = _number(market_cap)
    if free_cash_flow is None or not market_cap or market_cap <= 0:
        return None
    return free_cash_flow / market_cap


def dividend_cover_from(cashflow: pd.DataFrame | None) -> float | None:
    """Free cash flow over dividends paid, latest year; None when no dividend was paid."""
    free_cash_flow = _latest(cashflow, FREE_CASH_FLOW_ROWS)
    dividends = _latest(cashflow, DIVIDENDS_PAID_ROWS)
    if free_cash_flow is None or not dividends:
        return None
    return free_cash_flow / abs(dividends)


def momentum_12_1(history: pd.DataFrame | None, months: int = 12, skip_months: int = 1) -> float | None:
    """Price change from 12 months ago to 1 month ago (the "12-1" momentum measure).

    The latest month is skipped because very recent winners tend to give some
    of it back. Uses the last close on or before each date; None when the
    history doesn't reach back 12 months.
    """
    if history is None or "Close" not in history:
        return None
    closes = history["Close"].dropna()
    closes = closes[closes > 0]
    if closes.empty:
        return None
    index = pd.DatetimeIndex(closes.index)
    if index.tz is not None:
        index = index.tz_localize(None)
    closes = pd.Series(closes.values, index=index).sort_index()
    last_day = closes.index[-1]
    start_day = last_day - pd.DateOffset(months=months)
    end_day = last_day - pd.DateOffset(months=skip_months)
    # A few days' slack: the first close may fall just after the exact date.
    if closes.index[0] > start_day + timedelta(days=7):
        return None
    start = closes[closes.index <= start_day]
    end = closes[closes.index <= end_day]
    start_price = float(start.iloc[-1]) if not start.empty else float(closes.iloc[0])
    if end.empty or start_price <= 0:
        return None
    return float(end.iloc[-1]) / start_price - 1.0


def _statement(handle, name: str) -> pd.DataFrame | None:
    try:
        frame = getattr(handle, name)
    except Exception as exc:  # yfinance raises on unknown symbols and network errors
        log.debug("%s unavailable: %r", name, exc)
        return None
    return frame if isinstance(frame, pd.DataFrame) and not frame.empty else None


# Yahoo's industries whose cash belongs to customers.
_CUSTOMER_MONEY_INDUSTRIES = ("insurance", "banks", "financial conglomerates")


def holds_customer_money(industry) -> bool:
    """Banks and insurers: enterprise value, net debt and free cash flow count customers' money as theirs."""
    return str(industry or "").lower().startswith(_CUSTOMER_MONEY_INDUSTRIES)


def fetch_fundamentals(ticker_symbol: str) -> dict[str, float | None]:
    """Value, quality and balance sheet measures for one stock. Never raises.

    EV/EBIT uses the last twelve months' EBIT when Yahoo has it, otherwise
    the latest year's. EV/EBIT and the free cash flow yield are left out
    when the statements are in another currency than the share price
    (Yahoo's ``financialCurrency``), since the ratio would mix the two.
    For banks and insurers everything built on cash and debt is left out.
    """
    symbol = normalize_ticker(ticker_symbol)
    empty = {
        "ev_to_ebit": None,
        "gross_profit_to_assets": None,
        "roic": None,
        "operating_margin": None,
        "operating_margin_change": None,
        "f_score": None,
        "f_score_checks": None,
        "net_debt_to_ebitda": None,
        "interest_cover": None,
        "fcf_yield": None,
        "dividend_cover": None,
    }
    if not symbol:
        return empty
    try:
        handle = yahoo.ticker(symbol)
        income = _statement(handle, "income_stmt")
        balance = _statement(handle, "balance_sheet")
        ttm = _statement(handle, "ttm_income_stmt")
        cashflow = _statement(handle, "cashflow")
        info = yahoo.info(symbol)
    except Exception as exc:
        log.warning("%s: fundamentals unavailable: %r", symbol, exc)
        return empty

    margins = operating_margins_from(income)
    result = dict(empty)
    result["gross_profit_to_assets"] = gross_profit_to_assets_from(income, balance)
    result["roic"] = roic_from(income, balance)
    result["operating_margin"] = margins[0] if margins else None
    result["operating_margin_change"] = margins[0] - margins[1] if len(margins) >= 2 else None
    score, checks = piotroski_from(income, balance, cashflow)
    result["f_score"], result["f_score_checks"] = score, checks if score is not None else None
    result["net_debt_to_ebitda"] = net_debt_to_ebitda_from(balance, income)
    result["interest_cover"] = interest_cover_from(income)
    result["dividend_cover"] = dividend_cover_from(cashflow)

    if holds_customer_money(info.get("industry")):
        for key in ("net_debt_to_ebitda", "interest_cover", "dividend_cover"):
            result[key] = None
        return result
    price_currency = info.get("currency")
    statement_currency = info.get("financialCurrency")
    if not (price_currency and statement_currency and price_currency != statement_currency):
        ebit = _latest(ttm, EBIT_ROWS)
        if ebit is None:
            ebit = _latest(income, EBIT_ROWS)
        result["ev_to_ebit"] = ev_to_ebit_from(info.get("enterpriseValue"), ebit)
        result["fcf_yield"] = fcf_yield_from(cashflow, info.get("marketCap"))
    return result


def fetch_momentum(ticker_symbol: str) -> float | None:
    """12-1 month momentum from a 13-month price history; None without one. Never raises."""
    try:
        return momentum_12_1(fetch_history(ticker_symbol, period=f"{MOMENTUM_HISTORY_DAYS}d", interval="1d"))
    except Exception as exc:
        log.warning("%s: momentum unavailable: %r", ticker_symbol, exc)
        return None
