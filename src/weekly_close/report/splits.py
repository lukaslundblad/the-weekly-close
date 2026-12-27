"""Share splits: found in the price history and said in words (pure functions)."""
from __future__ import annotations

from datetime import date, timedelta

from weekly_close.report.model import Split

# How long a split is kept with the stock: long enough for the holdings page to ask about the share count.
KEPT_DAYS = 60
# Yahoo also enters spin-offs as splits, with a ratio close to one; those leave the number of shares alone.
LEAST_RATIO = 1.5


def split_from(history, today: date) -> Split | None:
    """The latest split in the price history's last ``KEPT_DAYS`` days."""
    if history is None or "Stock Splits" not in history.columns:
        return None
    column = history["Stock Splits"].fillna(0)
    for stamp, value in reversed(list(column[column > 0].items())):
        ratio = float(value)
        if today - stamp.date() > timedelta(days=KEPT_DAYS):
            return None
        if ratio >= LEAST_RATIO or ratio <= 1 / LEAST_RATIO:
            return Split(stamp.date().isoformat(), ratio)
    return None


def split_text(split: Split) -> str:
    """"Share split on 7 May: each old share became 4."; earlier prices already count in the new shares."""
    day = date.fromisoformat(split.day)
    when = f"on {day.day} {day.strftime('%b')}"
    if split.ratio >= 1:
        return f"Share split {when}: each old share became {split.ratio:g}. Earlier prices are shown in the new shares."
    return f"Reverse split {when}: {1 / split.ratio:g} old shares became one. Earlier prices are shown in the new shares."
