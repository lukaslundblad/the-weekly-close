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
from datetime import UTC, date, datetime, timedelta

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


# One analyst's guess is not worth a ratio.
MIN_ANALYSTS = 2


def forward_pe_from(
    estimates: pd.DataFrame | None, price, currency: str | None, last_year_end: date | None, today: date
) -> float | None:
    """The price against the profit per share analysts expect over the next 12 months.

    Yahoo's own ``forwardPE`` can rest on old estimates (it said 76 for Saab when
    today's gave 39) or on another currency than the price, so it is not used.
    The two yearly estimates are weighted by how much of the coming 12 months
    each covers. None for an expected loss, a single analyst, or estimates in
    another currency than the price.
    """
    price = _number(price)
    if estimates is None or price is None or last_year_end is None:
        return None
    # "0y" is the first year not reported yet; between its end and the report it no longer counts.
    left = min(max((last_year_end + timedelta(days=365) - today).days / 365, 0.0), 1.0)
    expected = 0.0
    for period, weight in (("0y", left), ("+1y", 1 - left)):
        if not weight:
            continue
        if period not in estimates.index:
            return None
        row = estimates.loc[period]
        average, analysts = _number(row.get("avg")), _number(row.get("numberOfAnalysts"))
        if average is None or analysts is None or analysts < MIN_ANALYSTS or row.get("currency", currency) != currency:
            return None
        expected += weight * average
    return price / expected if expected > 0 else None


def fetch_forward_pe(ticker_symbol: str, info: dict, today: date | None = None) -> float | None:
    """``forward_pe_from`` with Yahoo's estimates and the stock's ``.info``. Never raises."""
    try:
        year_end = datetime.fromtimestamp(info["lastFiscalYearEnd"], UTC).date()
        price = info.get("currentPrice") or info.get("regularMarketPrice")
        table = _frame(yahoo.ticker(ticker_symbol), "earnings_estimate")
        return forward_pe_from(table, price, info.get("currency"), year_end, today or date.today())
    except Exception as exc:  # no year end, or an unexpected answer
        log.debug("%s: no forward P/E: %r", ticker_symbol, exc)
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
