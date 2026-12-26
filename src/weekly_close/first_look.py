"""The longer story of a stock that is new on the watchlist: its last years as a business and as a share.

A weekly report says what changed since last week, which a new stock has
nothing to compare with. The first week it is on the list, the report shows
this instead. ``weekly-close look TICKER`` prints the same before a stock is
added.

The years come from Yahoo's yearly statements (usually four), the prices from
the ten-year history the dividends already use, so a first look costs one
extra price series: the home index.
"""
from __future__ import annotations

import logging
from datetime import timedelta

import pandas as pd

from weekly_close import yahoo
from weekly_close.beta import INDEXES, market_suffix
from weekly_close.dividends import HISTORY_PERIOD
from weekly_close.fundamentals import (
    NET_INCOME_ROWS,
    OPERATING_INCOME_ROWS,
    REVENUE_ROWS,
    SHARES_ROWS,
    holds_customer_money,
    statement_values,
)
from weekly_close.market_data import fetch_history
from weekly_close.report.first_look import business_line, lines
from weekly_close.report.model import BusinessYear, FirstLook
from weekly_close.results import read_table
from weekly_close.sectors import classify

log = logging.getLogger(__name__)

PRICE_YEARS = 5
# A shorter price history than this says little about how a share behaves.
MIN_PRICE_YEARS = 1.0
# The only home index that counts dividends; the others are prices alone.
INDEXES_WITH_DIVIDENDS = {"OSEBX.OL"}


def business_years(income: pd.DataFrame | None, margins: bool = True) -> list[BusinessYear]:
    """Sales and profit per financial year, oldest first; years without any number are left out.

    ``margins`` is off for companies whose "sales" are not sales: banks,
    insurers and investment companies.
    """
    if income is None or income.empty:
        return []
    ends = sorted((pd.Timestamp(column) for column in income.columns), reverse=True)
    empty = [None] * len(ends)
    sales = statement_values(income, REVENUE_ROWS) if margins else []
    operating = statement_values(income, OPERATING_INCOME_ROWS) if margins else []
    net = statement_values(income, NET_INCOME_ROWS)
    rows = zip(ends, sales or empty, operating or empty, net or empty, strict=True)
    years = [BusinessYear(end.year, *numbers) for end, *numbers in rows if any(n is not None for n in numbers)]
    return years[::-1]


def _closes(history: pd.DataFrame | None) -> pd.Series:
    """The last ``PRICE_YEARS`` years' closes, without time zones."""
    if history is None:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    closes = history["Close"].dropna()
    index = pd.DatetimeIndex(closes.index)
    closes.index = index.tz_localize(None) if index.tz is not None else index
    if closes.empty:
        return closes
    return closes[closes.index >= closes.index[-1] - pd.DateOffset(years=PRICE_YEARS)]


def _change(closes: pd.Series) -> float | None:
    return float(closes.iloc[-1] / closes.iloc[0]) - 1 if len(closes) > 1 and closes.iloc[0] > 0 else None


def shares_change(balance: pd.DataFrame | None, history: pd.DataFrame | None) -> float | None:
    """How much the number of shares moved over the yearly balance sheets.

    None after a split: Yahoo doesn't always adjust the older counts for it.
    """
    counts = [n for n in statement_values(balance, SHARES_ROWS) if n]
    if len(counts) < 2 or history is None:
        return None
    if "Stock Splits" in history.columns:
        splits = history["Stock Splits"].fillna(0)
        if (splits[splits.index >= splits.index[-1] - timedelta(days=365 * (len(counts) + 1))] != 0).any():
            return None
    return counts[0] / counts[-1] - 1


def first_look_from(
    income: pd.DataFrame | None,
    balance: pd.DataFrame | None,
    history: pd.DataFrame | None,
    index_history: pd.DataFrame | None,
    index_name: str | None = None,
    index_dividends: bool = False,
    currency: str | None = None,
    margins: bool = True,
) -> FirstLook | None:
    """None when there is neither a year nor a price history to tell about."""
    look = FirstLook(years=business_years(income, margins), currency=currency)
    look.shares_change = shares_change(balance, history)
    closes = _closes(history)
    span = (closes.index[-1] - closes.index[0]).days / 365.25 if len(closes) > 1 else 0.0
    if span >= MIN_PRICE_YEARS:
        look.price_years = round(span, 1)
        look.price_change = _change(closes)
        look.worst_fall = float((closes / closes.cummax() - 1).min())
        index = _closes(index_history)
        index = index[index.index >= closes.index[0]]
        # An index that starts much later would be compared over other years.
        if len(index) and (index.index[0] - closes.index[0]).days <= 14:
            look.index_name, look.index_change = index_name, _change(index)
            look.index_dividends = index_dividends
    return look if look.years or look.price_change is not None else None


def fetch_first_look(ticker_symbol: str) -> FirstLook | None:
    """The stock's first look from Yahoo; None without data. Never raises."""
    try:
        info = yahoo.info(ticker_symbol)
        kind = classify(ticker_symbol, info.get("sector"), info.get("industry"))
        symbol, name = INDEXES.get(market_suffix(ticker_symbol), (None, None))
        return first_look_from(
            read_table(ticker_symbol, "income_stmt"),
            read_table(ticker_symbol, "balance_sheet"),
            fetch_history(ticker_symbol, period=HISTORY_PERIOD, interval="1d"),
            fetch_history(symbol, period=HISTORY_PERIOD, interval="1d") if symbol else None,
            index_name=name,
            index_dividends=symbol in INDEXES_WITH_DIVIDENDS,
            currency=info.get("financialCurrency") or info.get("currency"),
            margins=kind != "investment" and not holds_customer_money(info.get("industry")),
        )
    except Exception as exc:
        log.warning("%s: first look unavailable: %r", ticker_symbol, exc)
        return None


def first_look_text(ticker_symbol: str) -> str | None:
    """The first look for the terminal: the company, what it does, and a sentence per line."""
    look = fetch_first_look(ticker_symbol)
    if look is None:
        return None
    info = yahoo.info(ticker_symbol)
    name = info.get("longName") or info.get("shortName") or ticker_symbol
    business = business_line(info.get("longBusinessSummary"))
    return "\n".join([f"{name} ({ticker_symbol})", "", *([business] if business else []), *lines(look)])
