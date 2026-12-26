"""The first look in words (``weekly_close/first_look.py`` holds the numbers)."""
from __future__ import annotations

import re
from collections.abc import Callable

from weekly_close.report.formatting import format_compact
from weekly_close.report.model import LEAST_MARGIN, BusinessYear, FirstLook

# Under this a change reads as "about the same".
SAME = 0.02
# Shares: options and rounding move the count a little every year.
SHARES_SAME = 0.03
# From here "worth 13.8 times" reads better than "up 1277%".
MANY_TIMES = 3.0
_SENTENCE_END = re.compile(r"(?<=[a-z0-9)])\.\s+(?=[A-Z])")


def business_line(summary: str | None) -> str | None:
    """What the company does: the first sentence of its profile."""
    if not summary:
        return None
    first = _SENTENCE_END.split(summary.strip(), maxsplit=1)[0]
    return first if first.endswith((".", "!", "?")) else f"{first}."


def margin(year: BusinessYear) -> float | None:
    if year.sales is None or year.operating_profit is None or year.sales <= 0:
        return None
    value = year.operating_profit / year.sales
    return value if value >= LEAST_MARGIN else None


def _pct(value: float) -> str:
    return f"{abs(value) * 100:.0f}%"


def _join(words: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]]))


def _known(look: FirstLook, value: Callable[[BusinessYear], float | None]) -> list[tuple[int, float]]:
    """The years that have ``value``, with it, oldest first."""
    return [(year.year, number) for year in look.years if (number := value(year)) is not None]


def sales_line(look: FirstLook) -> str | None:
    known = _known(look, lambda y: y.sales)
    if len(known) < 2 or known[0][1] <= 0 or known[-1][1] <= 0:
        return None
    (first, before), (last, now) = known[0], known[-1]
    change = now / before - 1
    if abs(change) < SAME:
        return f"Sales were {format_compact(now, look.currency)} in {last}, about the same as in {first}."
    yearly = (now / before) ** (1 / (last - first)) - 1 if last - first > 1 else 0.0
    pace = f", about {abs(yearly) * 100:.0f}% a year" if abs(yearly) >= 0.01 else ""
    return (f"Sales {'grew' if change > 0 else 'fell'} from {format_compact(before)} in {first} "
            f"to {format_compact(now, look.currency)} in {last}{pace}.")


def margin_text(look: FirstLook) -> str | None:
    known = _known(look, margin)
    if len(known) < 2:
        return None
    (first, before), (last, now) = known[0], known[-1]
    if last != look.years[-1].year:
        return None
    return f"The operating margin was {now * 100:.1f}% in {last}, against {before * 100:.1f}% in {first}."


def profit_line(look: FirstLook) -> str | None:
    """Net profit, for companies whose sales say little; and years with a loss for all."""
    known = _known(look, lambda y: y.net_profit)
    if not known:
        return None
    losses = [str(year) for year, profit in known if profit < 0]
    if len(losses) == len(known) > 1:
        return f"It made a loss every year from {losses[0]} to {losses[-1]}."
    lost = f"It made a loss in {_join(losses)}." if losses else ""
    if len(_known(look, lambda y: y.sales)) > 1 or len(known) < 2:
        return lost or None
    (first, before), (last, now) = known[0], known[-1]
    if now <= 0:
        return lost
    text = f"Net profit was {format_compact(now, look.currency)} in {last}"
    if before <= 0:
        return f"{text}. {lost}".strip()
    verb = "about the same as" if abs(now / before - 1) < SAME else "against"
    return f"{text}, {verb} {format_compact(before)} in {first}. {lost}".strip()


def shares_line(look: FirstLook) -> str | None:
    if look.shares_change is None or abs(look.shares_change) < SHARES_SAME or len(look.years) < 2:
        return None
    since = look.years[0].year
    if look.shares_change >= 1:
        return (f"There are {1 + look.shares_change:.1f} times as many shares as in {since}, "
                "so each one owns a smaller part of the company.")
    if look.shares_change > 0:
        return f"There are {_pct(look.shares_change)} more shares than in {since}, so each one owns a smaller part of the company."
    return f"There are {_pct(look.shares_change)} fewer shares than in {since}, so each one owns a larger part of the company."


def price_line(look: FirstLook) -> str | None:
    if look.price_change is None or not look.price_years:
        return None
    years = f"{look.price_years:.0f} years" if look.price_years >= 1.5 else "year"
    if look.price_change >= MANY_TIMES - 1:
        text = f"With dividends, the share is worth {look.price_change + 1:.1f} times what it was {'a year' if years == 'year' else years} ago"
    else:
        text = f"With dividends, the share is {'up' if look.price_change >= 0 else 'down'} {_pct(look.price_change)} in the last {years}"
    if look.index_change is not None and look.index_name:
        text += f"; {look.index_name} is {'up' if look.index_change >= 0 else 'down'} {_pct(look.index_change)}"
        if not look.index_dividends:
            text += ", its dividends not counted"
    text += "."
    if look.worst_fall is not None and look.worst_fall <= -0.1:
        text += f" At its worst it was {_pct(look.worst_fall)} below an earlier high."
    return text


def lines(look: FirstLook) -> list[str]:
    return [text for line in (sales_line, margin_text, profit_line, shares_line, price_line) if (text := line(look))]


def has_sales(look: FirstLook) -> bool:
    return any(year.sales is not None for year in look.years)
