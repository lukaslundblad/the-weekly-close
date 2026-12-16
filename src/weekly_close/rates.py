"""Swedish rates panel from the Riksbank's free SWEA API.

The policy rate, the 3-month treasury bill and the 2- and 10-year government bond
yields, each with its change over the week in basis points. Rates drive
property, bank and exporter stocks, which are large on the Stockholm
exchange; the currencies are already in the world-markets table.

API: ``https://api.riksbank.se/swea/v1/``, no key needed. Without a key it
allows 5 calls a minute and 1,000 a day, so the panel makes one call per
series (four in all), each fetching the last few weeks of observations.
``fetch_rates`` never raises: a failing series is left out, and when all
fail the panel says so.
"""
from __future__ import annotations

import json
import logging
import urllib.request
from datetime import date, timedelta
from collections.abc import Callable

from weekly_close import run_summary
from weekly_close.report.model import RateRow, RatesPanel

log = logging.getLogger(__name__)

BASE_URL = "https://api.riksbank.se/swea/v1"
USER_AGENT = "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"
TIMEOUT_SECONDS = 20
# Calendar days of observations fetched per series: enough for a week-ago
# value across holidays.
LOOKBACK_DAYS = 21

# (series id, name), in the order shown. Ids from the Riksbank's "Series for the API" page.
SERIES = (
    ("SECBREPOEFF", "Riksbank policy rate"),
    # STIBOR left the API in July 2020 (its series stop there); the 3-month
    # treasury bill is the short market rate the Riksbank still publishes daily.
    ("SETB3MBENCH", "Treasury bill, 3 months"),
    ("SEGVB2YC", "Government bond, 2 years"),
    ("SEGVB10YC", "Government bond, 10 years"),
)


def _get_json(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        body = response.read().decode("utf-8")
    # 204 No Content: no observations in the range.
    return json.loads(body) if body.strip() else []


def observations_from(payload) -> list[tuple[str, float]]:
    """``[{"date": "2026-12-04", "value": 1.75}, ...]`` as (ISO date, percent) pairs, oldest first."""
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        return []
    pairs = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        lowered = {str(key).lower(): value for key, value in item.items()}
        day, value = lowered.get("date"), lowered.get("value")
        try:
            pairs.append((str(day)[:10], float(value)))
        except (TypeError, ValueError):
            continue
    pairs.sort()
    return pairs


def rate_row(name: str, pairs: list[tuple[str, float]], as_of: date) -> RateRow | None:
    """The latest value on or before ``as_of`` and its change since the last value at least a week older."""
    known = [(day, value) for day, value in pairs if day <= as_of.isoformat()]
    if not known:
        return None
    latest_day, latest = known[-1]
    week_ago = (date.fromisoformat(latest_day) - timedelta(days=7)).isoformat()
    earlier = [value for day, value in known if day <= week_ago]
    change = latest - earlier[-1] if earlier else None
    return RateRow(
        name=name,
        value=latest / 100,
        week_change=None if change is None else change / 100,
        as_of=latest_day,
    )


def fetch_rates(
    as_of: date | None = None, get_json: Callable[[str], object] | None = None
) -> RatesPanel:
    """The panel for the week ending ``as_of`` (default today). Never raises."""
    as_of = as_of or date.today()
    get_json = get_json or _get_json
    start = (as_of - timedelta(days=LOOKBACK_DAYS)).isoformat()
    panel = RatesPanel()
    for series, name in SERIES:
        url = f"{BASE_URL}/Observations/{series}/{start}/{as_of.isoformat()}"
        try:
            row = rate_row(name, observations_from(get_json(url)), as_of)
        except Exception as exc:  # network errors, HTTP errors (429 when over the limit), bad JSON
            log.warning("Riksbank series %s unavailable: %r", series, exc)
            row = None
        if row is None:
            panel.missing.append(name)
        else:
            panel.rows.append(row)
    if not panel.rows:
        panel.failed = True
        run_summary.section_failed("Swedish rates")
    return panel
