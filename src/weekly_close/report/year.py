"""How the stocks have done this year, and the look back at the year in January's first report.

Pure functions over price histories. Prices are adjusted for splits and
dividends, so a stock's change is what an owner got, dividends included.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date

import pandas as pd

from weekly_close.report.formatting import format_fraction
from weekly_close.report.model import YearReview, YearStock

# The report made on one of the first days of January looks back: with a report every Sunday that is exactly one.
REVIEW_DAYS = 7


def _closes(history: pd.DataFrame | None) -> pd.Series | None:
    if history is None or "Close" not in history.columns or not isinstance(history.index, pd.DatetimeIndex):
        return None
    closes = history["Close"].dropna()
    return closes if len(closes) else None


def _year_with_start(closes: pd.Series, year: int) -> pd.Series | None:
    """The year's closes after the last one of the year before; None when either is missing."""
    before = closes[closes.index.year < year]
    during = closes[closes.index.year == year]
    if not len(before) or not len(during) or (during.index[0] - before.index[-1]).days > 31:
        return None
    return pd.concat([before.tail(1), during])


def year_change(history: pd.DataFrame | None, year: int) -> float | None:
    """The change over ``year``, or so far in it; None for a stock that was listed during the year."""
    closes = _closes(history)
    span = _year_with_start(closes, year) if closes is not None else None
    return float(span.iloc[-1] / span.iloc[0] - 1) if span is not None else None


def this_year_change(history: pd.DataFrame | None, today: date) -> float | None:
    """The change so far this year; None until the first close of the new year."""
    return year_change(history, today.year)


def year_to_review(today: date) -> int | None:
    return today.year - 1 if today.month == 1 and today.day <= REVIEW_DAYS else None


def _weeks(span: pd.Series) -> pd.Series:
    """Each week's change by its last trading day; the first counts from the last close of the year before."""
    fridays = [day.date().toordinal() + 4 - day.weekday() for day in span.index[1:]]
    ends = span.iloc[1:].groupby(fridays).tail(1)
    starts = ends.shift(1).fillna(span.iloc[0])
    return ends / starts - 1


def year_stock(ticker: str, history: pd.DataFrame | None, year: int, currency: str | None = None) -> YearStock:
    row = YearStock(ticker=ticker, currency=currency)
    closes = _closes(history)
    span = _year_with_start(closes, year) if closes is not None else None
    if span is None:
        return row
    row.change = float(span.iloc[-1] / span.iloc[0] - 1)
    weeks = _weeks(span)
    row.best_week, row.worst_week = float(weeks.max()), float(weeks.min())
    row.best_week_end = weeks.idxmax().date().isoformat()
    row.worst_week_end = weeks.idxmin().date().isoformat()
    if "Dividends" in history.columns:
        paid = pd.to_numeric(history["Dividends"], errors="coerce").fillna(0)
        row.dividends = float(paid[paid.index.year == year].sum())
    return row


def year_review(
    year: int,
    histories: Mapping[str, pd.DataFrame | None],
    currencies: Mapping[str, str | None],
    index_name: str | None = None,
    index_history: pd.DataFrame | None = None,
) -> YearReview | None:
    """The year for the whole list, best stock first; None when no stock has prices for all of it."""
    rows = [year_stock(ticker, history, year, currencies.get(ticker)) for ticker, history in histories.items()]
    if all(row.change is None for row in rows):
        return None
    rows.sort(key=lambda row: (row.change is None, -(row.change or 0)))
    index = year_change(index_history, year)
    return YearReview(year=year, stocks=rows, index_name=index_name if index is not None else None, index_change=index)


def _day(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day.day} {day:%B}"


def year_lines(review: YearReview) -> list[str]:
    """The year in a few sentences, in the style of "The week in two minutes"."""
    known = [row for row in review.stocks if row.change is not None]
    if not known:
        return []
    pct = lambda value: format_fraction(value, signed=True)  # noqa: E731
    lines = []
    if len(known) > 1:
        rose = sum(row.change > 0 for row in known)
        average = sum(row.change for row in known) / len(known)
        text = (f"**Your watchlist:** {rose} of {len(known)} stocks rose in {review.year}. "
                f"The same amount in each from the start of the year returned {pct(average)}")
        if review.index_change is not None:
            beat = sum(row.change > review.index_change for row in known)
            text += (f", against {pct(review.index_change)} for {review.index_name}. "
                     f"{beat} of the {len(known)} did better than {review.index_name}")
        lines.append(text + ".")
        lines.append(f"**Best and worst:** {known[0].ticker} {pct(known[0].change)}, {known[-1].ticker} {pct(known[-1].change)}.")
    best = max(known, key=lambda row: row.best_week)
    worst = min(known, key=lambda row: row.worst_week)
    lines.append(f"**Biggest weeks:** {best.ticker} {pct(best.best_week)} in the week to {_day(best.best_week_end)}, "
                 f"{worst.ticker} {pct(worst.worst_week)} in the week to {_day(worst.worst_week_end)}.")
    return lines


def year_note(review: YearReview) -> str:
    """What the numbers count, for the line under the table."""
    note = "The stocks are counted with dividends"
    if review.index_name:
        note += f" and {review.index_name} without, which flatters the stocks by the index's dividends, a few percent a year"
    note += ". This is today's list, whenever you added each stock."
    if len({row.currency for row in review.stocks if row.currency}) > 1:
        note += " Each stock is counted in its own currency, so exchange rates play no part."
    if any(row.change is None for row in review.stocks):
        note += " A dash means that prices for the whole year are missing, as for a stock listed during it."
    return note
