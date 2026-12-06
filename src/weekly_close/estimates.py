"""Earnings surprises and analyst estimate revisions, from yfinance.

Two of the better-documented signals after results: how far the latest
quarter's earnings per share beat or missed the analysts' estimate, and
whether analysts have been raising or cutting their estimates since. A
surprise against analyst forecasts gives a larger post-earnings drift than
one measured against the company's own past.

The ``*_from`` functions are pure (yfinance frames in, numbers out).
``fetch_estimates`` never raises and returns None when Yahoo has nothing,
which is common for smaller Swedish companies.
"""
from __future__ import annotations

import logging
import math

import pandas as pd

from weekly_close import yahoo
from weekly_close.report.model import EarningsSurprise, Estimates, EstimateRevisions

log = logging.getLogger(__name__)

# The estimate period followed for revisions: the current fiscal year, then the next quarter.
REVISION_PERIODS = ("0y", "0q")


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _frame(handle, name: str) -> pd.DataFrame | None:
    try:
        frame = getattr(handle, name)
    except Exception as exc:  # yfinance raises on unknown symbols and network errors
        log.debug("%s unavailable: %r", name, exc)
        return None
    return frame if isinstance(frame, pd.DataFrame) and not frame.empty else None


def _column(frame: pd.DataFrame, *names: str):
    lowered = {str(column).lower(): column for column in frame.columns}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def latest_surprise_from(history: pd.DataFrame | None) -> EarningsSurprise | None:
    """The newest quarter with both an actual and an estimated EPS."""
    if history is None or history.empty:
        return None
    actual_col = _column(history, "epsActual", "Reported EPS")
    estimate_col = _column(history, "epsEstimate", "EPS Estimate")
    if actual_col is None or estimate_col is None:
        return None
    rows = history.sort_index(ascending=False) if _sortable(history.index) else history
    for quarter, row in rows.iterrows():
        actual, estimate = _number(row[actual_col]), _number(row[estimate_col])
        if actual is None or estimate is None:
            continue
        surprise = (actual - estimate) / abs(estimate) if estimate else None
        return EarningsSurprise(quarter=_day(quarter), actual=actual, estimate=estimate, surprise=surprise)
    return None


def _sortable(index) -> bool:
    try:
        sorted(index)
    except TypeError:
        return False
    return True


def _day(value) -> str:
    return value.date().isoformat() if hasattr(value, "date") else str(value)[:10]


def revisions_from(revisions: pd.DataFrame | None, trend: pd.DataFrame | None) -> EstimateRevisions | None:
    """Analysts raising and cutting this year's EPS estimate over 30 days, and its change over 90 days."""
    for period in REVISION_PERIODS:
        up = down = change = None
        if revisions is not None and period in revisions.index:
            row = revisions.loc[period]
            up_col = _column(revisions, "upLast30days")
            down_col = _column(revisions, "downLast30days", "downLast30Days")
            up = _number(row[up_col]) if up_col is not None else None
            down = _number(row[down_col]) if down_col is not None else None
        if trend is not None and period in trend.index:
            row = trend.loc[period]
            current_col, old_col = _column(trend, "current"), _column(trend, "90daysAgo")
            current = _number(row[current_col]) if current_col is not None else None
            old = _number(row[old_col]) if old_col is not None else None
            if current is not None and old:
                change = (current - old) / abs(old)
        if up is not None or down is not None or change is not None:
            return EstimateRevisions(
                period="this year" if period == "0y" else "next quarter",
                up_30d=int(up or 0),
                down_30d=int(down or 0),
                change_90d=change,
            )
    return None


def fetch_estimates(ticker_symbol: str) -> Estimates | None:
    """The latest surprise and estimate revisions; None when Yahoo has neither. Never raises."""
    try:
        handle = yahoo.ticker(ticker_symbol)
        surprise = latest_surprise_from(_frame(handle, "earnings_history"))
        revisions = revisions_from(_frame(handle, "eps_revisions"), _frame(handle, "eps_trend"))
    except Exception as exc:
        log.warning("%s: estimates unavailable: %r", ticker_symbol, exc)
        return None
    if surprise is None and revisions is None:
        return None
    return Estimates(surprise=surprise, revisions=revisions)
