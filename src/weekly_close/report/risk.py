"""Two plain risk measures from a price history: how much the price swings
and the deepest fall from a high. Values are fractions (0.25 = 25%)."""
from __future__ import annotations

import math

import pandas as pd

from weekly_close.market_data import six_month_closes

TRADING_DAYS_PER_YEAR = 252
MIN_POINTS = 20  # fewer closes than this give a meaningless figure


def _closes(history: pd.DataFrame | None) -> pd.Series | None:
    if history is None or "Close" not in history:
        return None
    closes = six_month_closes(history)
    closes = closes[closes > 0]
    return closes if len(closes) >= MIN_POINTS else None


def annualized_volatility(history: pd.DataFrame | None) -> float | None:
    """Standard deviation of daily returns, scaled to a year."""
    closes = _closes(history)
    if closes is None:
        return None
    daily = closes.pct_change().dropna()
    value = float(daily.std()) * math.sqrt(TRADING_DAYS_PER_YEAR)
    return value if math.isfinite(value) else None


def max_drawdown(history: pd.DataFrame | None) -> float | None:
    """Largest fall from a previous high within the period, as a negative fraction."""
    closes = _closes(history)
    if closes is None:
        return None
    falls = closes / closes.cummax() - 1.0
    return float(falls.min())
