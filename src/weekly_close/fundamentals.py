"""Quality and value measures from yfinance's financial statements, plus 12-1 month momentum.

The research behind the choice: EV/EBIT led long-run comparisons of value
measures, gross profit to assets predicts returns about as well as
book-to-market, and 12-month momentum that skips the latest month is the
standard momentum measure. ROIC and the operating margin trend say whether
the business is good and getting better or worse.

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
REVENUE_ROWS = ("Total Revenue", "Operating Revenue")
GROSS_PROFIT_ROWS = ("Gross Profit",)
PRETAX_ROWS = ("Pretax Income",)
TAX_ROWS = ("Tax Provision",)
ASSETS_ROWS = ("Total Assets",)
INVESTED_CAPITAL_ROWS = ("Invested Capital",)
DEBT_ROWS = ("Total Debt",)
EQUITY_ROWS = ("Stockholders Equity", "Common Stock Equity")
CASH_ROWS = ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")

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


def operating_margins_from(income: pd.DataFrame | None) -> list[float]:
    """Yearly operating margins, newest first, for the years that have both lines."""
    operating = statement_values(income, OPERATING_INCOME_ROWS)
    revenue = statement_values(income, REVENUE_ROWS)
    margins = []
    for profit, sales in zip(operating, revenue, strict=False):
        if profit is None or not sales or sales <= 0:
            break
        margins.append(profit / sales)
    return margins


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


def fetch_fundamentals(ticker_symbol: str) -> dict[str, float | None]:
    """EV/EBIT, gross profit to assets, ROIC and operating margins for one stock. Never raises.

    EV/EBIT uses the last twelve months' EBIT when Yahoo has it, otherwise
    the latest year's. It is left out when the statements are in another
    currency than the share price (Yahoo's ``financialCurrency``), since the
    ratio would mix the two.
    """
    symbol = normalize_ticker(ticker_symbol)
    empty = {
        "ev_to_ebit": None,
        "gross_profit_to_assets": None,
        "roic": None,
        "operating_margin": None,
        "operating_margin_change": None,
    }
    if not symbol:
        return empty
    try:
        handle = yahoo.ticker(symbol)
        income = _statement(handle, "income_stmt")
        balance = _statement(handle, "balance_sheet")
        ttm = _statement(handle, "ttm_income_stmt")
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

    price_currency = info.get("currency")
    statement_currency = info.get("financialCurrency")
    if not (price_currency and statement_currency and price_currency != statement_currency):
        ebit = _latest(ttm, EBIT_ROWS)
        if ebit is None:
            ebit = _latest(income, EBIT_ROWS)
        result["ev_to_ebit"] = ev_to_ebit_from(info.get("enterpriseValue"), ebit)
    return result


def fetch_momentum(ticker_symbol: str) -> float | None:
    """12-1 month momentum from a 13-month price history; None without one. Never raises."""
    try:
        return momentum_12_1(fetch_history(ticker_symbol, period=f"{MOMENTUM_HISTORY_DAYS}d", interval="1d"))
    except Exception as exc:
        log.warning("%s: momentum unavailable: %r", ticker_symbol, exc)
        return None
