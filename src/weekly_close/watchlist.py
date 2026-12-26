"""The watchlist as a plain-text file, and finding tickers by company name.

`watchlist.txt` holds one stock per line: the Yahoo Finance ticker, then an
optional display name, then optionally a ``|`` and a thesis with a rule to
check each week (see ``thesis.py``) and similar companies to compare with
(``peers: SAND.ST, METSO.HE``, see ``peers.py``). Lines starting with ``#`` are comments::

    # The Weekly Close watchlist
    BRAV.ST      Bravida Holding AB | thesis: margin recovery; watch: operating_margin > 6%
    SWEC-B.ST    Sweco AB

A file (rather than the local database) can be edited by hand, reviewed in a
diff, and read by a scheduled run that has no local database.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from weekly_close.paths import WATCHLIST_PATH
from weekly_close.thesis import parse_annotation

_HEADER = (
    "# The Weekly Close watchlist: one stock per line.\n"
    "# Yahoo Finance ticker, then an optional name. Lines starting with # are ignored.\n"
    "# Optional thesis after a |, e.g.: | thesis: margin recovery; watch: operating_margin > 6%\n"
    "# Similar companies to compare with, also after the |: peers: SAND.ST, METSO.HE\n"
)

# Exchanges listed first in search results: the report has a Swedish focus.
# Yahoo codes: Stockholm, Copenhagen, Helsinki, Oslo.
NORDIC_EXCHANGES = ("STO", "CPH", "HEL", "OSL")


@dataclass(frozen=True)
class Entry:
    ticker: str
    name: str | None = None
    thesis: str | None = None  # "margin recovery"
    watch: str | None = None  # "operating_margin > 6%"
    peers: tuple[str, ...] = ()  # tickers of similar companies to compare with


def normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper()


def parse_watchlist(text: str) -> list[Entry]:
    entries: dict[str, Entry] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line, _, annotation = line.partition("|")
        ticker, _, name = line.strip().partition(" ")
        ticker = normalize_ticker(ticker)
        thesis, watch = parse_annotation(annotation)
        # A later duplicate replaces an earlier one, keeping its position.
        entries[ticker] = Entry(ticker, name.strip() or None, thesis, watch, parse_peers(annotation))
    return list(entries.values())


def parse_peers(annotation: str) -> tuple[str, ...]:
    """The tickers after ``peers:`` in a line's annotation, separated by commas."""
    for part in annotation.split(";"):
        key, _, value = part.partition(":")
        if key.strip().lower() == "peers":
            return tuple(normalize_ticker(ticker) for ticker in value.split(",") if ticker.strip())
    return ()


def _annotation(entry: Entry) -> str:
    parts = [f"thesis: {entry.thesis}"] if entry.thesis else []
    parts += [f"watch: {entry.watch}"] if entry.watch else []
    parts += [f"peers: {', '.join(entry.peers)}"] if entry.peers else []
    return f" | {'; '.join(parts)}" if parts else ""


def format_watchlist(entries: list[Entry]) -> str:
    width = max((len(entry.ticker) for entry in entries), default=0) + 4
    lines = [
        (f"{entry.ticker:<{width}}{entry.name or ''}".rstrip() + _annotation(entry))
        for entry in sorted(entries, key=lambda entry: entry.ticker)
    ]
    return _HEADER + "".join(line + "\n" for line in lines)


def load_watchlist(
    path: Path | None = None, connection: sqlite3.Connection | None = None
) -> list[Entry]:
    """Read the watchlist file.

    If the file does not exist yet and `connection` holds a watchlist from an
    earlier version (which kept it in the database), that list is written to
    the file once and returned. `path` defaults to `WATCHLIST_PATH`.
    """
    path = path or WATCHLIST_PATH
    if path.exists():
        return parse_watchlist(path.read_text(encoding="utf-8"))
    if connection is None:
        return []
    from weekly_close.storage import get_watchlist

    entries = [Entry(normalize_ticker(ticker), name) for ticker, name in get_watchlist(connection)]
    if entries:
        save_watchlist(entries, path)
        print(f"Moved the watchlist from the database to {path}.")
    return entries


def save_watchlist(entries: list[Entry], path: Path | None = None) -> None:
    path = path or WATCHLIST_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    # newline="\n": the same bytes on every OS, so the file diffs cleanly in git.
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(format_watchlist(entries))


def add_to_watchlist(ticker: str, name: str | None = None, path: Path | None = None) -> Entry | None:
    """Add (or rename) a stock; returns the entry, or None for empty input."""
    ticker = normalize_ticker(ticker)
    if not ticker:
        return None
    existing = {entry.ticker: entry for entry in load_watchlist(path)}
    entries = [entry for entry in existing.values() if entry.ticker != ticker]
    # Renaming a stock keeps its thesis and peers.
    earlier = existing.get(ticker)
    entry = Entry(
        ticker,
        name.strip() if name and name.strip() else None,
        earlier.thesis if earlier else None,
        earlier.watch if earlier else None,
        earlier.peers if earlier else (),
    )
    save_watchlist(entries + [entry], path)
    return entry


def remove_from_watchlist(ticker: str, path: Path | None = None) -> bool:
    """Remove a stock; returns False when it was not on the watchlist."""
    ticker = normalize_ticker(ticker)
    entries = load_watchlist(path)
    kept = [entry for entry in entries if entry.ticker != ticker]
    if len(kept) == len(entries):
        return False
    save_watchlist(kept, path)
    return True


@dataclass(frozen=True)
class SearchResult:
    ticker: str
    name: str
    exchange: str


def search_stocks(query: str, max_results: int = 8) -> list[SearchResult]:
    """Stocks matching a company name or ticker, Nordic listings first.

    Uses Yahoo Finance's search through yfinance. Returns an empty list when
    the search fails.
    """
    if not query or not query.strip():
        return []
    try:
        import yfinance as yf

        quotes = yf.Search(query.strip(), max_results=max_results * 2, news_count=0).quotes
    except Exception:
        return []

    results = []
    for quote in quotes or []:
        if quote.get("quoteType") != "EQUITY" or not quote.get("symbol"):
            continue
        name = (quote.get("longname") or quote.get("shortname") or "").strip()
        results.append(SearchResult(quote["symbol"], " ".join(name.split()), quote.get("exchange") or ""))

    def rank(result: SearchResult) -> int:
        return NORDIC_EXCHANGES.index(result.exchange) if result.exchange in NORDIC_EXCHANGES else len(NORDIC_EXCHANGES)

    results.sort(key=rank)  # stable: keeps Yahoo's relevance order within each group
    return results[:max_results]
