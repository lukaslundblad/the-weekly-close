"""A stock's dividends in words: the change, the trend and when the next one comes (pure functions)."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from weekly_close.report.model import Dividends, StockSnapshot

MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
# A smaller change than this is the same dividend (rounding after a split).
SAME = 0.005
# Companies that report in another currency often set the dividend in it. Yahoo converts each payment, so
# a change up to this size may be the exchange rate: Equinor raised its dollars while the kroner fell 24%.
EXCHANGE_RATE = 0.30
# Under this share of the market value, buybacks mostly cover the shares handed to employees.
LEAST_BUYBACKS = 0.005


def change(dividends: Dividends) -> float | None:
    """The latest finished year against the one before, a fraction; None without two years to compare."""
    years = dividends.years
    if len(years) < 2 or not years[-2].amount:
        return None
    return years[-1].amount / years[-2].amount - 1


def table_yield(stock: StockSnapshot) -> float | None:
    """The latest finished year's dividend over the price, so it fits the amount beside it.

    Yahoo's yield is the newest payment times the payments a year, which
    differs when they vary.
    """
    years = stock.dividends.years if stock.dividends else []
    return years[-1].amount / stock.last_close if years and stock.last_close else None


def years_text(dividends: Dividends) -> str:
    """The years before the latest finished one: "2024 4.80, 2025 5.20", with one-off payments beside."""
    return ", ".join(
        f"{year.year} {year.amount:.2f}" + (f" (and {year.extra:.2f} extra)" if year.extra else "")
        for year in dividends.years[:-1]
    )


def raises_in_a_row(dividends: Dividends) -> int:
    """How many finished years in a row the dividend went up, counted back from the latest."""
    count = 0
    for before, after in zip(reversed(dividends.years[:-1]), reversed(dividends.years[1:]), strict=True):
        if not before.amount or after.amount / before.amount - 1 < SAME:
            break
        count += 1
    return count


def may_be_currency(dividends: Dividends) -> bool:
    """Whether the change is small enough to come from the exchange rate, for a company with accounts abroad."""
    moved = change(dividends)
    return bool(dividends.reports_in) and moved is not None and SAME <= abs(moved) <= EXCHANGE_RATE


def trend_text(dividends: Dividends) -> str:
    """"raised 5 years in a row", "raised", "unchanged", "cut", "stopped", "started"; "" without two years."""
    years = dividends.years
    if len(years) < 2:
        return ""
    before, after = years[-2].amount, years[-1].amount
    if not after:
        return "none paid" if not before else "stopped"
    if not before:
        return "paid again"
    moved = after / before - 1
    if may_be_currency(dividends):
        return "may be the exchange rate"
    if moved <= -SAME:
        return "cut"
    if moved < SAME:
        return "unchanged"
    row = raises_in_a_row(dividends)
    if row < 2 or dividends.reports_in:
        return "raised"
    # Every year on record went up: there may have been more before them.
    return f"raised {'at least ' if row == len(years) - 1 else ''}{row} years in a row"


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def months_text(dividends: Dividends) -> str:
    """"May and October": the months of the latest finished year's ex-dividend days."""
    names = [MONTHS[month - 1] for month in dividends.months if 1 <= month <= 12]
    return _join(names) if names else ""


def next_text(dividends: Dividends) -> str:
    """"6 May 2027" when it has been announced, else "usually May, Oct"."""
    try:
        day = date.fromisoformat(dividends.next_day or "")
    except ValueError:
        months = [MONTHS[month - 1][:3] for month in dividends.months if 1 <= month <= 12]
        return f"usually {', '.join(months)}" if months else ""
    return f"{day.day} {MONTHS[day.month - 1][:3]} {day.year}"


def buybacks(dividends: Dividends | None) -> float | None:
    """The latest year's buybacks as a share of the market value, when they are large enough to matter."""
    share = dividends.buybacks if dividends else None
    return share if share is not None and share >= LEAST_BUYBACKS else None


def note(stocks: Iterable[StockSnapshot]) -> str:
    """What the dividend table's columns mean."""
    stocks = list(stocks)
    text = (
        "Per share over the latest full year, compared with the year before. "
        "You get a dividend if you own the share before its ex-dividend day."
    )
    if any(buybacks(stock.dividends) for stock in stocks):
        text += (
            " Buybacks: what the company spent on its own shares in its latest financial year, as a part of its market "
            "value. Fewer shares make each one a larger part of the company."
        )
    if any(stock.dividends and may_be_currency(stock.dividends) for stock in stocks):
        text += (
            " May be the exchange rate: the company reports in another currency and may set its dividend in it, "
            "so the change here can come from the currency alone."
        )
    return text


def pays(dividends: Dividends | None) -> bool:
    """Whether there is a dividend to show: paid in the latest finished year, this year, or announced."""
    if dividends is None:
        return False
    latest = dividends.years[-1].amount if dividends.years else 0
    return bool(latest or dividends.this_year or dividends.next_day)
