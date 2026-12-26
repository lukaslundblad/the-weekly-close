"""Beta: how much a stock has moved with its home market.

Yahoo's own figure compares with an American index over five years, which says
little about a Nordic share: it gave Saab 0.05, as if the share ignored the
market. This one compares weekly moves with the local index over the price
history that momentum already uses, about a year and a half.
"""
from __future__ import annotations

import logging

import pandas as pd

from weekly_close.fundamentals import MOMENTUM_HISTORY_DAYS
from weekly_close.market_data import fetch_history

log = logging.getLogger(__name__)

# The local index by ticker suffix, and how a sentence names it. "" is the United States.
INDEXES = {
    "ST": ("^OMX", "the Stockholm index"),
    "OL": ("OSEBX.OL", "the Oslo index"),
    "CO": ("^OMXC25", "the Copenhagen index"),
    "HE": ("^OMXH25", "the Helsinki index"),
    "": ("^GSPC", "the S&P 500"),
}
# Fewer weeks than this and one unusual week decides the number.
MIN_WEEKS = 50


def market_suffix(ticker: str) -> str:
    return ticker.rpartition(".")[2].upper() if "." in ticker else ""


def _weekly_moves(history: pd.DataFrame) -> pd.Series:
    closes = history["Close"].dropna()
    index = pd.DatetimeIndex(closes.index)
    closes.index = index.tz_localize(None) if index.tz is not None else index
    # "W-FRI" also puts a week's last close on its Friday when Friday was a holiday.
    return closes.resample("W-FRI").last().pct_change().dropna()


def beta_from(history: pd.DataFrame | None, index_history: pd.DataFrame | None) -> float | None:
    """The stock's average move for a 1% move in the index, from weekly closes."""
    if history is None or index_history is None:
        return None
    moves = pd.concat([_weekly_moves(history), _weekly_moves(index_history)], axis=1, join="inner").dropna()
    if len(moves) < MIN_WEEKS:
        return None
    spread = float(moves.iloc[:, 1].var())
    return float(moves.iloc[:, 0].cov(moves.iloc[:, 1])) / spread if spread > 0 else None


def fetch_beta(ticker_symbol: str) -> float | None:
    """``beta_from`` against the stock's own market; None for markets not in ``INDEXES``. Never raises."""
    try:
        symbol, _ = INDEXES.get(market_suffix(ticker_symbol), (None, None))
        if symbol is None:
            return None
        period = f"{MOMENTUM_HISTORY_DAYS}d"
        return beta_from(fetch_history(ticker_symbol, period), fetch_history(symbol, period))
    except Exception as exc:
        log.warning("%s: beta unavailable: %r", ticker_symbol, exc)
        return None
