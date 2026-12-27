"""Memory of the news items and press releases earlier reports already showed.

Each report should lead with what is new since the last one. The state is a
small JSON file rather than the SQLite database, so a scheduled cloud run can
carry it between runs (for example with ``actions/cache`` or by committing it):

    {"version": 1, "tickers": {"SWEC-B.ST": {"<item key>": "2026-12-04"}}}

Press releases are kept in the same place, with ``press:`` in front of the key.
Each key maps to the date the item was first shown. Old entries are pruned so
the file stays small. The file location is ``output/seen_news.json`` by
default, or ``WEEKLY_CLOSE_STATE_PATH`` when that is set.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from collections.abc import Iterable, Mapping
from urllib.parse import urlsplit, urlunsplit

from weekly_close.paths import OUTPUT_DIR

STATE_VERSION = 1
DEFAULT_STATE_PATH = OUTPUT_DIR / "seen_news.json"
STATE_PATH_VARIABLE = "WEEKLY_CLOSE_STATE_PATH"
# Long enough that a press release is never shown as new twice, short enough
# that the file stays small.
KEEP_DAYS = 400
# In front of a press release's key. News and releases are remembered apart, so
# a release that also appears in the news feed is still new in its own list.
PRESS_PREFIX = "press:"


def state_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    configured = (env.get(STATE_PATH_VARIABLE) or "").strip()
    return Path(configured) if configured else DEFAULT_STATE_PATH


def item_key(item: Mapping[str, Any]) -> str | None:
    """A stable identity for a news item: its link, else its title.

    Query strings and fragments are dropped because feeds add tracking
    parameters (``utm_source``...) that change between fetches.
    """
    link = str(item.get("link") or "").strip()
    if link:
        parts = urlsplit(link)
        if parts.scheme and parts.netloc:
            path = parts.path.rstrip("/") or "/"
            return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, "", ""))
    title = " ".join(str(item.get("title") or "").split()).casefold()
    return f"title:{title}" if title else None


def release_keys(release: Mapping[str, Any]) -> set[str]:
    """What a press release is recognised by: its link, and its title with the day.

    The same release has another link at another source, so either one counts.
    The day is needed because some titles repeat ("Major shareholder
    announcement").
    """
    keys = {item_key(release)}
    title, day = item_key({"title": release.get("title")}), release.get("day")
    if title and day:
        keys.add(f"{day} {title}")
    return {PRESS_PREFIX + key for key in keys if key}


@dataclass
class SeenNews:
    """Which items each ticker's earlier reports showed, and when first shown."""

    tickers: dict[str, dict[str, str]] = field(default_factory=dict)
    # True when no state existed yet: the first report treats nothing as "new",
    # because everything would be.
    first_run: bool = False
    # True when the state holds no press releases yet, as in a file from before
    # they were remembered: that report marks no release as new either.
    first_press_run: bool = False

    def is_new(self, ticker: str, item: Mapping[str, Any]) -> bool:
        key = item_key(item)
        if key is None or self.first_run:
            return False
        return key not in self.tickers.get(ticker.upper(), {})

    def split(self, ticker: str, items: Iterable[Mapping[str, Any]]) -> tuple[list, list]:
        """Items not shown before, and items shown before, in their original order."""
        new: list = []
        seen: list = []
        for item in items:
            (new if self.is_new(ticker, item) else seen).append(item)
        return new, seen

    def remember(self, ticker: str, items: Iterable[Mapping[str, Any]], today: date) -> None:
        shown = self.tickers.setdefault(ticker.upper(), {})
        for item in items:
            key = item_key(item)
            if key is not None:
                shown.setdefault(key, today.isoformat())

    def is_new_release(self, ticker: str, release: Mapping[str, Any]) -> bool:
        keys = release_keys(release)
        if not keys or self.first_run or self.first_press_run:
            return False
        return not keys & self.tickers.get(ticker.upper(), {}).keys()

    def remember_releases(self, ticker: str, releases: Iterable[Mapping[str, Any]], today: date) -> None:
        shown = self.tickers.setdefault(ticker.upper(), {})
        for release in releases:
            for key in release_keys(release):
                shown.setdefault(key, today.isoformat())

    def prune(self, today: date, keep_days: int = KEEP_DAYS) -> None:
        cutoff = (today - timedelta(days=keep_days)).isoformat()
        for ticker in list(self.tickers):
            kept = {key: day for key, day in self.tickers[ticker].items() if day >= cutoff}
            if kept:
                self.tickers[ticker] = kept
            else:
                del self.tickers[ticker]


def load_seen(path: Path | None = None) -> SeenNews:
    """Read the state; a missing or unreadable file starts fresh (first run)."""
    path = state_path() if path is None else Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return SeenNews(first_run=True)
    except (OSError, ValueError):
        # A damaged file must not stop the report; the next save replaces it.
        return SeenNews(first_run=True)

    tickers = data.get("tickers") if isinstance(data, dict) else None
    if data.get("version") != STATE_VERSION or not isinstance(tickers, dict):
        return SeenNews(first_run=True)
    clean = {
        str(ticker).upper(): {str(k): str(v) for k, v in items.items()}
        for ticker, items in tickers.items()
        if isinstance(items, dict)
    }
    has_releases = any(key.startswith(PRESS_PREFIX) for items in clean.values() for key in items)
    return SeenNews(tickers=clean, first_press_run=not has_releases)


def save_seen(state: SeenNews, path: Path | None = None) -> Path:
    """Write the state atomically, so an interrupted run can't leave half a file."""
    path = state_path() if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": STATE_VERSION, "tickers": state.tickers}
    text = json.dumps(payload, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    return path
