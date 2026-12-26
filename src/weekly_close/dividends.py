"""What a stock pays in dividends, when, and whether the dividend is growing.

From the payments in Yahoo's price history (adjusted for splits, by
ex-dividend date) and the calendar's next ex-dividend date. Years are calendar
years, and only finished ones are compared: a company that pays in May and
October has paid half its dividend in June. The current year counts as
finished once it has as many payments as the year before, or once the dates
of last year's payments have passed.

``dividends_from`` is pure. ``fetch_dividends`` never raises; it returns None
when Yahoo has no answer, and a ``Dividends`` without years for a company that
has paid nothing.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Iterable
from datetime import date, timedelta
from statistics import median

from weekly_close import yahoo
from weekly_close.company_data import fetch_earnings_calendar
from weekly_close.fundamentals import statement_values
from weekly_close.market_data import fetch_history
from weekly_close.report.model import Dividends, DividendYear
from weekly_close.results import read_table

log = logging.getLogger(__name__)

# Finished years kept: enough for the change over five years.
YEARS_KEPT = 6
HISTORY_PERIOD = "10y"
# How long after last year's date a payment may still come before it counts as missing.
LATE_DAYS = 60
EXTRA_TIMES = 2.0
# Without its one-off, a year should come near the one beside it.
LEAST_LEFT = 0.6


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _finished(year: int, by_year: dict[int, list[date]], expected: int, today: date) -> bool:
    """Whether ``year`` has had all the payments to expect, judged by the last year that had any.

    ``expected`` is that year's number of payments, without a one-off.
    """
    if year < today.year:
        return True
    paying = max((earlier for earlier in by_year if earlier < year), default=None)
    if paying is None:
        return False
    if len(by_year.get(year, [])) >= expected:
        return True
    return today > max(by_year[paying]) + timedelta(days=365 * (year - paying) + LATE_DAYS)


def _split_extra(year: int, by_year: dict[int, list[float]]) -> tuple[list[float], float]:
    """The year's ordinary payments, and a one-off on top (0 without one).

    Yahoo doesn't mark extra dividends. One counts as such when the year has
    more payments than the years next to it, its largest is at least
    ``EXTRA_TIMES`` the middle one, and the rest still comes near what a year
    beside it paid. Nordea kept its large spring dividend and added a small
    one in August: nothing there is a one-off.
    """
    amounts = by_year.get(year, [])
    beside = [len(by_year[near]) for near in (year - 1, year + 1) if near in by_year]
    if len(amounts) < 2 or not beside or len(amounts) <= max(beside):
        return amounts, 0.0
    largest = max(amounts)
    rest = list(amounts)
    rest.remove(largest)
    usual = min(sum(by_year[near]) for near in (year - 1, year + 1) if near in by_year)
    if largest < EXTRA_TIMES * median(rest) or sum(rest) < LEAST_LEFT * usual:
        return amounts, 0.0
    return rest, largest


def dividends_from(
    payments: Iterable[tuple[date, float]], today: date, next_day: date | None = None, payout: float | None = None
) -> Dividends:
    """Yearly totals and dates from single payments (ex-dividend date, amount per share)."""
    paid = sorted((day, amount) for day, amount in payments if amount > 0 and day <= today)
    result = Dividends(next_day=next_day.isoformat() if next_day and next_day > today else None, payout=payout)
    if not paid:
        return result
    by_year: dict[int, list[date]] = {}
    amounts: dict[int, list[float]] = {}
    for day, amount in paid:
        by_year.setdefault(day.year, []).append(day)
        amounts.setdefault(day.year, []).append(amount)
    # A year without a payment between two others is a real zero.
    finished = [
        year for year in range(min(by_year), today.year + 1)
        if _finished(year, by_year, len(_split_extra(max((y for y in amounts if y < year), default=year), amounts)[0]), today)
    ]
    for year in finished[-YEARS_KEPT:]:
        ordinary, extra = _split_extra(year, amounts)
        result.years.append(DividendYear(year, round(sum(ordinary), 4), len(ordinary), round(extra, 4)))
    if today.year not in finished and today.year in amounts:
        result.this_year = round(sum(amounts[today.year]), 4)
    result.last_day, result.last_amount = paid[-1][0].isoformat(), round(paid[-1][1], 4)
    # The latest finished year with payments says which months to expect.
    usual = next((by_year[year] for year in reversed(finished) if year in by_year), [])
    result.months = sorted({day.month for day in usual})
    return result


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def buybacks_from(cashflow, info: dict) -> tuple[float | None, int | None]:
    """What the company spent on its own shares in its latest financial year over its market value, and the year.

    Shares sold the same year are taken off. None without any, or when the accounts are in another currency than
    the share.
    """
    value = _number(info.get("marketCap"))
    if cashflow is None or not value or value <= 0 or info.get("currency") != info.get("financialCurrency"):
        return None, None
    sold = next(iter(statement_values(cashflow, ("Net Common Stock Issuance",))), None)
    if sold is None or sold >= 0:
        return None, None
    return -sold / value, max(column.year for column in cashflow.columns)


def fetch_dividends(ticker_symbol: str, today: date | None = None) -> Dividends | None:
    """The stock's dividends; None when Yahoo has no price history to read them from. Never raises."""
    today = today or date.today()
    try:
        history = fetch_history(ticker_symbol, period=HISTORY_PERIOD, interval="1d")
        if history is None or "Dividends" not in history.columns:
            return None
        column = history["Dividends"]
        payments = [
            (day.date(), amount)
            for day, value in column[column > 0].items()
            if (amount := _number(value)) is not None
        ]
        calendar = fetch_earnings_calendar(ticker_symbol)
        next_day = _day(calendar[0].get("Ex-Dividend Date")) if calendar else None
        info = yahoo.info(ticker_symbol)
        payout = _number(info.get("payoutRatio"))
        found = dividends_from(payments, today, next_day, payout if payout and payout > 0 else None)
        found.buybacks, found.buybacks_year = buybacks_from(read_table(ticker_symbol, "cashflow"), info)
        share, accounts = info.get("currency"), info.get("financialCurrency")
        found.reports_in = accounts if share and accounts and accounts != share else None
        return found
    except Exception as exc:
        log.warning("%s: dividends unavailable: %r", ticker_symbol, exc)
        return None
