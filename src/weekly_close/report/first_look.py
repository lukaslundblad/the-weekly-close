"""The first look in words (``weekly_close/first_look.py`` holds the numbers)."""
from __future__ import annotations

import re

from weekly_close.report.formatting import format_compact
from weekly_close.report.model import BusinessYear, FirstLook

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
    return year.operating_profit / year.sales


def _pct(value: float) -> str:
    return f"{abs(value) * 100:.0f}%"


def _join(words: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]]))


def _ends(look: FirstLook, value) -> tuple[BusinessYear, BusinessYear] | None:
    """The first and last year with ``value``, when there are two."""
    known = [year for year in look.years if value(year) is not None]
    return (known[0], known[-1]) if len(known) > 1 else None


def sales_line(look: FirstLook) -> str | None:
    ends = _ends(look, lambda y: y.sales)
    if ends is None or ends[0].sales <= 0 or ends[1].sales <= 0:
        return None
    first, last = ends
    now, before = format_compact(last.sales, look.currency), format_compact(first.sales)
    change = last.sales / first.sales - 1
    if abs(change) < SAME:
        return f"Sales were {now} in {last.year}, about the same as in {first.year}."
    yearly = (last.sales / first.sales) ** (1 / (last.year - first.year)) - 1 if last.year > first.year else change
    pace = f", about {abs(yearly) * 100:.0f}% a year" if last.year - first.year > 1 and abs(yearly) >= 0.01 else ""
    return f"Sales {'grew' if change > 0 else 'fell'} from {before} in {first.year} to {now} in {last.year}{pace}."


def margin_text(look: FirstLook) -> str | None:
    ends = _ends(look, margin)
    if ends is None:
        return None
    first, last = ends
    return f"The operating margin was {margin(last) * 100:.1f}% in {last.year}, against {margin(first) * 100:.1f}% in {first.year}."


def profit_line(look: FirstLook) -> str | None:
    """Net profit, for companies whose sales say little; and years with a loss for all."""
    known = [year for year in look.years if year.net_profit is not None]
    if not known:
        return None
    losses = [str(year.year) for year in known if year.net_profit < 0]
    if len(losses) == len(known) > 1:
        return f"It made a loss every year from {losses[0]} to {losses[-1]}."
    lost = f"It made a loss in {_join(losses)}." if losses else ""
    if _ends(look, lambda y: y.sales) is not None or len(known) < 2:
        return lost or None
    first, last = known[0], known[-1]
    if last.net_profit <= 0:
        return lost
    if first.net_profit <= 0:
        return f"Net profit was {format_compact(last.net_profit, look.currency)} in {last.year}. {lost}".strip()
    verb = "about the same as" if abs(last.net_profit / first.net_profit - 1) < SAME else "against"
    text = f"Net profit was {format_compact(last.net_profit, look.currency)} in {last.year}, {verb} {format_compact(first.net_profit)} in {first.year}."
    return f"{text} {lost}".strip()


def shares_line(look: FirstLook) -> str | None:
    if look.shares_change is None or abs(look.shares_change) < SHARES_SAME or len(look.years) < 2:
        return None
    since = look.years[0].year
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
