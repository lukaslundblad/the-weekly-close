"""Press releases from Yahoo Finance, for companies that don't publish on Cision.

Yahoo lists newswire releases (GlobeNewswire, PR Newswire, Business Wire...)
per ticker, through yfinance. That covers companies such as Pandora and BTS
Group. The list also holds other companies' releases that mention the stock,
mostly market research, so only those that name the company up front are kept.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from weekly_close import yahoo
from weekly_close.news.cision import _GENERIC_NAME_TOKENS, _classify_announcement

log = logging.getLogger(__name__)

# How far into the text the company must be named when the title doesn't. Its
# own releases say who they are from at once; others mention it further down.
_NAMED_WITHIN = 200
# Research firms' reports on a whole market, which list the companies in it,
# sometimes in the title. The largest one names itself in every release.
_RESEARCH_FIRM_RE = re.compile(r"\bresearch ?and ?markets\b", re.IGNORECASE)
_MARKET_REPORT_RE = re.compile(r"\bmarket\b.*\b(forecast|report|size|share|trends|outlook|analysis)\b", re.IGNORECASE)
# Fetched before filtering, so that market research can't crowd out the rest.
_FETCH_COUNT = 20


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _name_pattern(company_name: str) -> re.Pattern[str] | None:
    """Matches the company name without its legal form: "BTS Group AB" -> "BTS Group"."""
    words = _text(company_name).split()
    while words and _is_generic(words[-1]):
        words.pop()
    while words and _is_generic(words[0]):
        words.pop(0)
    if not words:
        return None
    return re.compile(rf"(?<!\w){re.escape(' '.join(words))}(?!\w)", re.IGNORECASE)


def _is_generic(word: str) -> bool:
    return all(part in _GENERIC_NAME_TOKENS for part in re.split(r"[^a-z0-9]+", word.lower()) if part)


def _is_own_release(title: str, summary: str, company: re.Pattern[str]) -> bool:
    if _RESEARCH_FIRM_RE.search(f"{title} {summary}"):
        return False
    if company.search(title):
        return True
    return bool(company.search(summary[:_NAMED_WITHIN])) and not _MARKET_REPORT_RE.search(title)


def releases_from(items: Any, company_name: str, max_items: int = 5) -> list[dict[str, Any]]:
    """The company's own releases among yfinance's items, newest first, each once."""
    pattern = _name_pattern(company_name)
    if pattern is None or not isinstance(items, list):
        return []
    releases: dict[tuple[str, str], dict[str, Any]] = {}
    for item in items:
        content = item.get("content") if isinstance(item, dict) else None
        if not isinstance(content, dict):
            continue
        title, published = _text(content.get("title")), _text(content.get("pubDate"))
        summary = _text(content.get("summary")) or _text(content.get("description"))
        if not title or not _is_own_release(title, summary, pattern):
            continue
        url = content.get("canonicalUrl")
        release = {
            "title": title,
            "link": _text(url.get("url")) if isinstance(url, dict) else "",
            "pubDate": published,
            "description": summary or None,
            "type": _classify_announcement(title, published),
        }
        if summary:
            release["content"] = summary
        # The same release often arrives through more than one newswire.
        releases.setdefault((title.casefold(), published[:10]), release)
    return sorted(releases.values(), key=lambda release: release["pubDate"], reverse=True)[:max_items]


def fetch_yahoo_press_releases(company_name: str, ticker: str, max_items: int = 5) -> list[dict[str, Any]]:
    """The company's own recent press releases on Yahoo; empty when there are none or Yahoo is down."""
    try:
        items = yahoo.ticker(ticker).get_news(count=_FETCH_COUNT, tab="press releases")
    except Exception as exc:
        log.warning("%s: press releases from Yahoo unavailable: %r", ticker, exc)
        return []
    return releases_from(items, company_name, max_items)
