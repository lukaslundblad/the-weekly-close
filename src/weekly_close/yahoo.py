"""One ``yf.Ticker`` and one ``.info`` per symbol for the length of a report run.

Several modules read the same stock's ``.info`` (metrics, company profile,
ownership, the watchlist table). Each read used to be its own request to
Yahoo, up to four per stock per run. Inside ``run_cache()`` the first read is
kept and every later one reuses it, which makes runs faster and lowers the
risk of Yahoo rate limits on the scheduled job.

Outside ``run_cache()`` nothing is kept, so one-off calls (and tests) always
see fresh data.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any
from collections.abc import Iterator, Mapping

import yfinance as yf

_lock = threading.Lock()
_depth = 0
_tickers: dict[str, Any] = {}
_infos: dict[str, dict] = {}


# What ``chart_info`` keeps, under the same names as in ``.info``.
CHART_KEYS = ("longName", "shortName", "currency", "regularMarketPrice", "fiftyTwoWeekHigh")


def _key(symbol: str) -> str:
    return symbol.strip().upper()


@contextmanager
def run_cache() -> Iterator[None]:
    """Keep tickers and ``.info`` for the duration of the block (nestable)."""
    global _depth
    with _lock:
        _depth += 1
    try:
        yield
    finally:
        with _lock:
            _depth -= 1
            if _depth == 0:
                _tickers.clear()
                _infos.clear()


def ticker(symbol: str):
    """A ``yf.Ticker`` for ``symbol``; the same object within a run."""
    key = _key(symbol)
    with _lock:
        cached = _tickers.get(key) if _depth else None
    if cached is not None:
        return cached
    created = yf.Ticker(symbol)
    with _lock:
        if _depth:
            # Another thread may have created one meanwhile; keep the first.
            created = _tickers.setdefault(key, created)
    return created


def info(symbol: str) -> dict:
    """The ticker's ``.info``, or ``{}`` when Yahoo fails; fetched once per run.

    Failed or empty answers are not kept, so the next caller tries again.
    """
    key = _key(symbol)
    with _lock:
        cached = _infos.get(key) if _depth else None
    if cached is not None:
        return cached
    try:
        handle = ticker(symbol)
        data = handle.info
    except Exception:
        # yfinance raises on unknown symbols and network errors.
        return {}
    if not isinstance(data, dict) or not data:
        return {}
    with _lock:
        if _depth:
            _infos[key] = data
    return data


def chart_info(symbol: str) -> dict:
    """What Yahoo's price chart says about the stock, or ``{}`` when it fails.

    Has the same keys as ``info`` for the name, currency, price and 52-week
    high, and comes from another service, which often answers when ``info``
    does not.
    """
    try:
        data = ticker(symbol).get_history_metadata()
    except Exception:
        return {}
    # yfinance returns its own mapping type, not a dict. Only these keys are
    # read: some of the others make it send another request.
    return {key: data[key] for key in CHART_KEYS if key in data} if isinstance(data, Mapping) else {}
