"""Routine share buyback notices, combined into one release with a total.

A company buying back its own shares has to report the purchases every week,
in near-identical press releases. Shown one by one they fill the list and push
out real news, so they become one line with the shares and the amount added up.
"""
from __future__ import annotations

import html
import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from weekly_close.report.formatting import format_compact, format_count

log = logging.getLogger(__name__)

# Notices published in this many days are added up; the report shows releases this recent.
BUYBACK_WINDOW_DAYS = 30
_WORKERS = 4

# English and Swedish words for a buyback; the Swedish ones match Swedish-language titles.
_BUYBACK_RE = re.compile(r"\brepurchas|\bbuy-?\s?backs?\b|\båterköp", re.IGNORECASE)
# A routine notice names the week or the days it covers ("vecka" and "v." are Swedish for week).
_PERIOD_RE = re.compile(
    r"\b(?:week|vecka|v\.)\s*\d{1,2}\b"
    r"|\b\d{1,2}(?:\s+[^\W\d]+)?,?(?:\s+20\d\d)?\s*[-–—]\s*\d{1,2}\s+[^\W\d]+",
    re.IGNORECASE,
)
# News about the programme itself stays a release of its own (English and Swedish).
_PROGRAMME_NEWS_RE = re.compile(
    r"\b(?:initiat|launch|start|resol|decid|conclud|complet|clos|terminat|extend|increas"
    r"|inled|påbörja|beslut|avslut|slutför|förläng|utök)",
    re.IGNORECASE,
)

_NUMBER = r"\d{1,3}(?:[ ,.]\d{3})+|\d+"
# "a total of 49,594 ordinary shares", "in total 156,600 own series B shares"
_SHARES_RE = re.compile(rf"\btotal(?: of)? ({_NUMBER}) (?:[a-z]+ ){{0,4}}shares\b", re.IGNORECASE)
# The amount column's heading: "Total transaction value (SEK)"
_CURRENCY_RE = re.compile(r"\bvalue(?: per day)? \(([A-Z]{3})\)", re.IGNORECASE)


@dataclass(frozen=True)
class Repurchase:
    """What one notice says was bought. ``amount`` is None when it isn't stated clearly."""

    shares: int
    amount: int | None = None
    currency: str | None = None


def is_buyback_notice(title: str | None) -> bool:
    """True for a routine report of buybacks made in a given week or period."""
    return bool(
        title and _BUYBACK_RE.search(title) and _PERIOD_RE.search(title) and not _PROGRAMME_NEWS_RE.search(title)
    )


def _whole(text: str) -> int:
    return int(re.sub(r"\D", "", text))


def repurchase_from(text: str | None) -> Repurchase | None:
    """The shares bought, and the amount paid from the table's total row; None when neither can be read."""
    text = " ".join(html.unescape(text or "").split())
    stated = _SHARES_RE.search(text)
    if not stated:
        return None
    shares = _whole(stated[1])
    currency = _CURRENCY_RE.search(text)
    if not shares or not currency:
        return Repurchase(shares) if shares else None
    # "Total 49,594 7,468,434" or "Total ... during week 51 2026 100,746 291.9241 29,410,186".
    # The row must repeat the stated shares, so a total since the start is never picked up.
    count = r"[ ,.]?".join(re.findall(r"\d{1,3}", f"{shares:,}"))
    row = re.search(
        rf"\btotal\b[^.]{{0,60}}?(?<![\d,.]){count} (?:(\d+[.,]\d{{2,}}) )?(\d{{1,3}}(?:([ ,.])\d{{3}})(?:\3\d{{3}})*)(?![\d,.]\d)",
        text[currency.end():],
        re.IGNORECASE,
    )
    if not row:
        return Repurchase(shares)
    return Repurchase(shares, _whole(row[2]), currency[1].upper())


def _published(item: dict[str, Any]) -> date | None:
    try:
        return datetime.fromisoformat(item.get("pubDate") or "").date()
    except ValueError:
        return None


def _title(texts: list[str | None], first_day: date) -> str:
    """The line's wording. A total is given only when every notice could be read, never a partial one."""
    notices = f"{len(texts)} notices since {first_day.day} {first_day:%B}"
    bought = [repurchase_from(text) for text in texts]
    read = [b for b in bought if b is not None]
    if len(read) < len(bought):
        return f"Share buybacks: {notices}"
    total = f"{format_count(sum(b.shares for b in read))} shares"
    amounts = [b.amount for b in read if b.amount is not None]
    currencies = {b.currency for b in read}
    if len(amounts) == len(read) and len(currencies) == 1:
        total += f" for {format_compact(sum(amounts), currencies.pop())}"
    return f"Share buybacks: {total} in total ({notices})"


def merge_buyback_notices(
    items: list[dict[str, Any]], fetch_text: Callable[[str], str | None], today: date | None = None
) -> list[dict[str, Any]]:
    """Releases (newest first) with the recent routine buyback notices as one, in the newest one's place.

    Older notices are dropped, since they would only take the place of news.
    The combined release links to the newest notice and carries its text.
    """
    notices = [(day, item) for item in items if is_buyback_notice(item.get("title")) and (day := _published(item))]
    if len(notices) < 2:
        return items
    since = (today or datetime.now(UTC).date()) - timedelta(days=BUYBACK_WINDOW_DAYS)
    recent = [(day, item) for day, item in notices if day >= since] or notices[:1]
    newest = recent[0][1]
    combined = newest
    if len(recent) > 1:
        def text_of(item: dict[str, Any]) -> str | None:
            try:
                return fetch_text(item["link"]) if item.get("link") else None
            except Exception as exc:
                log.warning("could not read a buyback notice: %r", exc)
                return None

        with ThreadPoolExecutor(_WORKERS) as pool:
            texts = list(pool.map(text_of, [item for _, item in recent]))
        combined = {**newest, "title": _title(texts, recent[-1][0])}
        if texts[0]:
            combined["content"] = texts[0]
    dropped = {id(item) for _, item in notices if item is not newest}
    return [combined if item is newest else item for item in items if id(item) not in dropped]
