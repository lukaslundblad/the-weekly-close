""""Coming up": watchlist events in the next two weeks, gathered from the
earnings-calendar records (company reports and ex-dividend days)."""
from __future__ import annotations

import re
from datetime import date, timedelta
from collections.abc import Iterable, Mapping

DEFAULT_DAYS = 14
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# Record keys as yfinance names them, and how the event reads in the report.
_EVENTS = (
    (("Earnings Date", "earningsDate"), "reports results"),
    (("Ex-Dividend Date",), "goes ex-dividend"),
)


def _first_date(value) -> date | None:
    """First ISO date in a value; a date range such as '2027-01-28 – 2027-02-03'
    gives its first day."""
    if value is None:
        return None
    match = _ISO_DATE.search(str(value))
    if not match:
        return None
    try:
        return date.fromisoformat(match.group())
    except ValueError:
        return None


def upcoming_events(
    records_by_ticker: Mapping[str, Iterable[Mapping]],
    today: date,
    days: int = DEFAULT_DAYS,
) -> list[tuple[date, str, str]]:
    """(day, ticker, what) for events from today up to ``days`` ahead, by date."""
    last = today + timedelta(days=days)
    events = set()
    for ticker, records in records_by_ticker.items():
        for record in records or []:
            for keys, what in _EVENTS:
                for key in keys:
                    when = _first_date(record.get(key))
                    if when and today <= when <= last:
                        events.add((when, ticker, what))
    return sorted(events)
