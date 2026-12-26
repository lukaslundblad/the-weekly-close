from __future__ import annotations

import math
import time

import threading
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from weekly_close import yahoo
from weekly_close.estimates import fetch_forward_pe

INDEX_SYMBOLS = {
    "swedish": "^OMXS30",
    "us": "^GSPC",
}

TICKER_ALIAS_MAP = {
    "BRAV-B.ST": "BRAV.ST",
    "BRAV-A.ST": "BRAV.ST",
    "PNDORA.ST": "PNDORA.CO",
    "PANDORA.ST": "PNDORA.CO",
    "PANDORA.CO": "PNDORA.CO",
    "VCAR-B.ST": "VOLCAR-B.ST",
    "VCAR.ST": "VOLCAR-B.ST",
}


def normalize_ticker(ticker: str) -> str:
    ticker = ticker.strip().upper()
    return TICKER_ALIAS_MAP.get(ticker, ticker)


PRICE_COLUMNS = ("Open", "High", "Low", "Close", "Volume")


def normalize_history(history):
    """A price table in the one shape the report relies on, or None if it can't be read as one.

    Every price passes through here, whichever call it came from: one plain
    column per field, numbers only, and no zero, negative or infinite prices.
    Unusable values become NaN, which the calculations already skip.
    """
    if history is None or not isinstance(history, pd.DataFrame) or history.empty:
        return None
    history = history.copy()
    if isinstance(history.columns, pd.MultiIndex):
        level = next((n for n in range(history.columns.nlevels) if "Close" in history.columns.get_level_values(n)), None)
        if level is None:
            return None
        history.columns = history.columns.get_level_values(level)
    history = history.loc[:, ~history.columns.duplicated()]
    if "Close" not in history.columns:
        return None
    for column in PRICE_COLUMNS:
        if column in history.columns:
            values = pd.to_numeric(history[column], errors="coerce")
            usable = values.abs() < float("inf")
            history[column] = values.where(usable if column == "Volume" else usable & (values > 0))
    return None if history["Close"].dropna().empty else history


def _history_is_valid(history):
    return history is not None


def _try_history(symbol: str, period: str, interval: str):
    try:
        return normalize_history(yahoo.ticker(symbol).history(period=period, interval=interval))
    except Exception:
        return None


# yf.download collects results in module-level state, so two threads must not
# run it at the same time. It is only the fallback when Ticker.history fails.
_download_lock = threading.Lock()


def _try_download(symbol: str, period: str, interval: str):
    try:
        with _download_lock:
            history = yf.download(symbol, period=period, interval=interval, progress=False, threads=False)
        return normalize_history(history)
    except Exception:
        return None


# Price histories fetched during this run. Several report sections need the
# same stock's history; downloading it once makes the report faster and keeps
# every section's numbers identical while markets are open.
HISTORY_CACHE_SECONDS = 15 * 60
_history_cache: dict[tuple[str, str, str], tuple[float, object]] = {}


def clear_history_cache() -> None:
    _history_cache.clear()


def fetch_history(ticker_symbol: str, period: str = "1mo", interval: str = "1d"):
    """Price history from yfinance, reused for 15 minutes within a run.

    Returns a copy, so a caller changing it can't affect the others. Failed
    fetches are not cached, so the next caller tries again.
    """
    key = (normalize_ticker(ticker_symbol), period, interval)
    cached = _history_cache.get(key)
    if cached is not None and time.monotonic() - cached[0] < HISTORY_CACHE_SECONDS:
        return cached[1].copy()
    history = _fetch_history_uncached(ticker_symbol, period, interval)
    if history is not None:
        _history_cache[key] = (time.monotonic(), history)
        return history.copy()
    return None


def _fetch_history_uncached(ticker_symbol: str, period: str, interval: str):
    ticker_symbol = normalize_ticker(ticker_symbol)
    if not ticker_symbol:
        return None

    history = _try_history(ticker_symbol, period, interval)
    if _history_is_valid(history):
        return history

    alt_symbol = TICKER_ALIAS_MAP.get(ticker_symbol)
    if alt_symbol and alt_symbol != ticker_symbol:
        history = _try_history(alt_symbol, period, interval)
        if _history_is_valid(history):
            return history

    history = _try_download(ticker_symbol, period, interval)
    if _history_is_valid(history):
        return history

    if alt_symbol and alt_symbol != ticker_symbol:
        history = _try_download(alt_symbol, period, interval)
        if _history_is_valid(history):
            return history

    return None


def fetch_stock_data(ticker_symbol: str, days: int):
    if days <= 0:
        return None
    return fetch_history(ticker_symbol, period=f"{days}d", interval="1d")


def fetch_index_data(index_symbol: str, days: int):
    return fetch_stock_data(index_symbol, days)


# Trading days in six months. A "180d" request returns 180 *trading* days, over
# eight months, so everything labelled "6 months" cuts its closes to this.
SIX_MONTHS_DAYS = 126


def six_month_closes(history):
    """The closes behind every "6 months" figure: the start value and the 126 trading days after it."""
    return history["Close"].dropna().tail(SIX_MONTHS_DAYS + 1)


def calculate_price_change(history, lookback_days: int):
    if history is None or history.empty or lookback_days <= 0:
        return None

    close_prices = history["Close"].dropna()
    if len(close_prices) < 2:
        return None

    latest = close_prices.iloc[-1]
    if lookback_days >= len(close_prices):
        start = close_prices.iloc[0]
    else:
        start = close_prices.iloc[-(lookback_days + 1)]

    return (latest - start) / start if start != 0 else None


def close_a_week_before(closes, today: date | None = None) -> float | None:
    """The close that "1 week" is counted from: the last one at least seven days before the week's end.

    Once the trading week is over that end is its Friday, even when exchanges
    were closed then. Five trading days back would reach into the week before
    in every week with a holiday. During the week the end is the latest close.
    """
    if len(closes) < 2:
        return None
    end = closes.index[-1].date()
    friday = end + timedelta(days=4 - end.weekday())
    if (today or date.today()) > friday > end:
        end = friday
    earlier = closes[[day.date() <= end - timedelta(days=7) for day in closes.index]]
    return float(earlier.iloc[-1] if len(earlier) else closes.iloc[0])


def calculate_week_change(history, today: date | None = None) -> float | None:
    if history is None or history.empty:
        return None
    closes = history["Close"].dropna()
    if not isinstance(closes.index, pd.DatetimeIndex):
        return calculate_price_change(history, 5)
    start = close_a_week_before(closes, today)
    return float(closes.iloc[-1]) / start - 1 if start else None


def calculate_intraday_change(history):
    if history is None or history.empty:
        return None

    latest_row = history.iloc[-1]
    open_price = latest_row.get("Open")
    close_price = latest_row.get("Close")
    if open_price is None or close_price is None or open_price == 0:
        return None
    if isinstance(open_price, float) and math.isnan(open_price):
        return None

    return (close_price - open_price) / open_price


def _percent_to_fraction(value):
    """Convert a percent number (2.47 == 2.47%) to a fraction (0.0247).

    yfinance reports ``dividendYield`` as a percent number, unlike most other
    ratios, so it is converted here to keep every metric a fraction.
    """
    try:
        return float(value) / 100
    except (TypeError, ValueError):
        return None


def fetch_stock_metrics(ticker_symbol: str) -> dict[str, float | None]:
    ticker_symbol = normalize_ticker(ticker_symbol)
    if not ticker_symbol:
        return {}

    # Empty when Yahoo fails; the report then shows N/A for every metric.
    info = yahoo.info(ticker_symbol)
    if not info:
        return {}

    return {
        "pe_ratio": info.get("trailingPE"),
        "forward_pe": fetch_forward_pe(ticker_symbol, info),
        "peg_ratio": info.get("pegRatio"),
        "eps": info.get("epsTrailingTwelveMonths"),
        "dividend_yield": _percent_to_fraction(info.get("dividendYield")),
        "market_cap": info.get("marketCap"),
        "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
        "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
        "average_volume": info.get("averageVolume"),
        "currency": info.get("currency") or yahoo.chart_info(ticker_symbol).get("currency"),
    }


def summarize_performance(history):
    if history is None or history.empty:
        return {}

    performance = {
        "today": calculate_price_change(history, 1),
        "one_week": calculate_week_change(history),
        "six_months": calculate_price_change(history, SIX_MONTHS_DAYS),
    }
    if performance["today"] is None:
        performance["today"] = calculate_intraday_change(history)
    return performance
