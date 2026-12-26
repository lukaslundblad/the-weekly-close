"""A company's latest quarter: its numbers, what was expected, and how the share took it.

Shared by the results-day email (``results_day.py``) and the weekly report.
The numbers come from Yahoo's quarterly statements and its table of earnings
per share against estimates. A quarter counts as the reported one when it
ended at most ``QUARTER_AGE_DAYS`` before the report: the one before is older.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

import pandas as pd

from weekly_close import yahoo
from weekly_close.beta import INDEXES, market_suffix
from weekly_close.company_data import fetch_earnings_calendar
from weekly_close.fundamentals import NET_INCOME_ROWS, OPERATING_INCOME_ROWS, sales_values, statement_values
from weekly_close.report.model import ComingReport, EarningsSurprise, PressRelease
from weekly_close.report.results import Figure, Reaction, Results
from weekly_close.sectors import classify

log = logging.getLogger(__name__)

# Nordic companies report at most two to three months after the quarter, and
# the quarter before that one ended at least three months earlier still.
QUARTER_AGE_DAYS = 92
# A report date that moves by less than this is the same report, moved.
SAME_REPORT_DAYS = 45


def iso_day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def as_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def read_table(ticker: str, name: str) -> pd.DataFrame | None:
    """One of yfinance's tables, or None when Yahoo has none or fails."""
    try:
        frame = getattr(yahoo.ticker(ticker), name)
    except Exception as exc:  # yfinance raises on unknown symbols and network errors
        log.debug("%s: %s unavailable: %r", ticker, name, exc)
        return None
    return frame if isinstance(frame, pd.DataFrame) and not frame.empty else None


def report_day(ticker: str) -> date | None:
    """The day of the next report, or of the latest until Yahoo moves on."""
    calendar = fetch_earnings_calendar(ticker)
    return iso_day(calendar[0].get("Earnings Date")) if calendar else None


def _cell(frame: pd.DataFrame | None, row: Any, column: str) -> float | None:
    if frame is None or row not in frame.index or column not in frame.columns:
        return None
    value = frame.loc[row, column]
    return as_number(value.iloc[0] if isinstance(value, pd.Series) else value)


def fetch_coming_report(ticker: str, day: date) -> ComingReport:
    """The analysts' estimates for the quarter about to be reported."""
    earnings, revenue = read_table(ticker, "earnings_estimate"), read_table(ticker, "revenue_estimate")
    return ComingReport(
        day=day.isoformat(),
        eps=_cell(earnings, "0q", "avg"),
        eps_year_ago=_cell(earnings, "0q", "yearAgoEps"),
        # Yahoo writes 0 when no analyst follows the sales.
        revenue=_cell(revenue, "0q", "avg") or None,
        revenue_year_ago=_cell(revenue, "0q", "yearAgoRevenue") or None,
    )


def _quarters(values: Any) -> list[tuple[date, Any]]:
    """Quarter ends as dates with their original label, newest first."""
    dated = [(day, value) for value in values if (day := iso_day(value))]
    return sorted(dated, key=lambda pair: pair[0], reverse=True)


def _reported_quarter(quarters: list[tuple[date, Any]], day: date) -> tuple[date, Any] | None:
    return next((q for q in quarters if timedelta(0) <= day - q[0] <= timedelta(days=QUARTER_AGE_DAYS)), None)


def _year_before(quarters: list[tuple[date, Any]], quarter: date) -> Any | None:
    # Within ten days: some companies end their quarters on a weekday.
    return next((label for end, label in quarters if abs((quarter - end).days - 365) <= 10), None)


def own_eps(statement: pd.DataFrame | None, quarter: date, counted: float) -> float | None:
    """The company's own earnings per share when it differs from the analysts' way of counting (``counted``)."""
    label = next((value for end, value in _quarters(statement.columns) if end == quarter), None) if statement is not None else None
    own = _cell(statement, "Basic EPS", label) if label is not None else None
    if own is None or abs(own - counted) <= max(SAME_EPS * abs(own), 0.015):
        return None
    return own


def add_own_eps(ticker: str, surprise: EarningsSurprise | None) -> None:
    """Puts the company's own earnings per share beside the analysts' in the latest surprise."""
    info = yahoo.info(ticker)
    quarter = iso_day(surprise.quarter) if surprise else None
    if surprise is not None and quarter is not None and info.get("financialCurrency") in (None, info.get("currency")):
        surprise.own = own_eps(read_table(ticker, "quarterly_income_stmt"), quarter, surprise.actual)


def figures_from(
    statement: pd.DataFrame | None, history: pd.DataFrame | None, expected: ComingReport, day: date,
    same_currency: bool = True,
) -> tuple[date | None, list[Figure]]:
    """The reported quarter's end and its key numbers; no figures when Yahoo doesn't have it yet."""
    figures: list[Figure] = []
    ended = None
    quarters = _quarters(statement.columns) if statement is not None else []
    current = _reported_quarter(quarters, day)
    if statement is not None and current is not None:
        ended, label = current
        before = _year_before(quarters, ended)
        for key, title, rows in (
            ("sales", "Sales", None),
            ("operating_profit", "Operating profit", REPORTED_OPERATING_ROWS),
            ("net_profit", "Net profit", NET_INCOME_ROWS),
        ):
            def value(quarter, rows=rows):
                table = statement[[quarter]]
                return next(iter(statement_values(table, rows) if rows else sales_values(table)), None)

            now = value(label)
            if now is None:
                continue
            then = value(before) if before is not None else None
            if key == "operating_profit" and before is not None:
                # Both quarters from the same row: the reported one can be missing for one of them.
                pairs = [(value(label, (row,)), value(before, (row,))) for row in REPORTED_OPERATING_ROWS]
                now, then = next((pair for pair in pairs if None not in pair), (now, None))
            if key == "sales":
                then = then or expected.revenue_year_ago
            figures.append(Figure(key, title, now, then, expected.revenue if key == "sales" else None))
    history_quarters = _quarters(history.index) if history is not None else []
    current = _reported_quarter(history_quarters, day)
    if history is not None and current is not None and (eps := _cell(history, current[1], "epsActual")) is not None:
        ended = ended or current[0]
        before = _year_before(history_quarters, current[0])
        then = _cell(history, before, "epsActual") if before is not None else None
        # The estimate Yahoo keeps with the outcome is the last one before the report.
        estimate = _cell(history, current[1], "epsEstimate")
        figures.append(Figure(
            "eps", "Earnings per share", eps,
            then if then is not None else expected.eps_year_ago,
            estimate if estimate is not None else expected.eps,
            own=own_eps(statement, current[0], eps) if same_currency else None,
        ))
    return ended, figures


def reaction_from(closes: pd.Series | None, index: pd.Series | None, day: date, after_close: bool) -> Reaction | None:
    """The share's move from the close before the report; None until the report day has a close."""

    def move(series: pd.Series | None, last: date | None = None) -> tuple[float, date] | None:
        if series is None:
            return None
        days = [(stamp.date(), float(value)) for stamp, value in series.dropna().items() if value]
        before = [value for d, value in days if d < day]
        since = [(d, value) for d, value in days if d >= day and (last is None or d <= last)]
        if not before or not since:
            return None
        end = since[-1] if last is not None else since[min(1 if after_close else 0, len(since) - 1)]
        return end[1] / before[-1] - 1, end[0]

    share = move(closes)
    if share is None:
        return None
    market = move(index, last=share[1])
    return Reaction(change=share[0], index_change=market[0] if market else None, days=2 if share[1] > day and after_close else 1)


def fetch_closes(ticker: str, day: date) -> pd.Series | None:
    try:
        history = yahoo.ticker(ticker).history(start=day - timedelta(days=14), end=day + timedelta(days=14))
    except Exception as exc:  # yfinance raises on unknown symbols and network errors
        log.warning("%s: prices unavailable: %r", ticker, exc)
        return None
    return history["Close"] if isinstance(history, pd.DataFrame) and "Close" in history and len(history) else None


# Closer than this, the two ways of counting earnings per share say the same (basic and diluted, rounding).
SAME_EPS = 0.03
# The operating profit as the company states it; Yahoo's own "Operating Income" leaves some items out
# (Volvo Car: -4.8B against the -5.6B in its report).
REPORTED_OPERATING_ROWS = ("Total Operating Income As Reported", *OPERATING_INCOME_ROWS)
# How long a report counts as this week's.
WEEK_DAYS = 7
# Yearly reports come out weeks after the results. The Swedish word matches Swedish titles.
_ANNUAL_REPORT_RE = re.compile(r"annual report|årsredovisning", re.IGNORECASE)


def latest_results(
    ticker: str,
    name: str,
    announced: ComingReport | None,
    coming: ComingReport | None,
    releases: Iterable[PressRelease],
    closes: pd.Series | None,
    today: date,
) -> Results | None:
    """The report of the past week for the weekly report; None when there was none.

    The day comes from ``announced``, which an earlier week's report saved, or
    from a press release with results. A day that has passed is only a report
    if there are numbers, a release, or Yahoo has moved on to the ``coming`` one.
    """

    def recent(day: date | None) -> bool:
        return day is not None and timedelta(0) <= today - day < timedelta(days=WEEK_DAYS)

    released = [
        day for release in releases
        if release.financial_report and not _ANNUAL_REPORT_RE.search(release.title) and recent(day := iso_day(release.day))
    ]
    planned = iso_day(announced.day) if announced else None
    day = planned if recent(planned) else max(released, default=None)
    if day is None:
        return None
    expected = announced if announced and day == planned else ComingReport(day=day.isoformat())
    info = yahoo.info(ticker)
    investment_company = classify(ticker, info.get("sector"), info.get("industry")) == "investment"
    ended, figures = figures_from(
        read_table(ticker, "quarterly_income_stmt"), read_table(ticker, "earnings_history"), expected, day,
        same_currency=info.get("financialCurrency") in (None, info.get("currency")),
    )
    if investment_company:
        figures = [figure for figure in figures if figure.key != "sales"]
    next_day = iso_day(coming.day) if coming else None
    moved_on = next_day is not None and (next_day - day).days >= SAME_REPORT_DAYS
    if not figures and not released and not moved_on:
        return None
    symbol, index_name = INDEXES.get(market_suffix(ticker), (None, None))
    index = fetch_closes(symbol, day) if symbol else None
    return Results(
        ticker=ticker,
        name=name,
        day=day.isoformat(),
        quarter_end=ended.isoformat() if ended else None,
        currency=info.get("financialCurrency") or info.get("currency"),
        figures=figures,
        expected_sales=None if investment_company else expected.revenue,
        expected_eps=expected.eps,
        reaction=reaction_from(closes, index, day, after_close=market_suffix(ticker) == ""),
        index_name=index_name,
        investment_company=investment_company,
    )


def fetch_next_report(ticker: str, today: date) -> ComingReport | None:
    """The day of the next report with today's estimates; None when Yahoo has no day ahead. Never raises."""
    try:
        day = report_day(ticker)
        return fetch_coming_report(ticker, day) if day is not None and day > today else None
    except Exception as exc:
        log.warning("%s: next report unavailable: %r", ticker, exc)
        return None
