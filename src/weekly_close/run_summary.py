"""What happened during one report run, logged as a short summary at the end.

A scheduled run has no one watching it, so the log should say at a glance
which stocks and sources worked and whether the AI outlook came from the
model or the rule-based fallback, e.g.:

    Run summary: 6 stocks in 41.2 s; 5 built, 1 failed (BAD.ST); no price data: none;
    overview sections failed: none; AI outlook: 4 model, 1 cached, 1 rule-based

Recording is a no-op outside a run, so library calls and tests need no setup.
Stocks are built in parallel, so every update takes a lock.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from collections.abc import Iterator

log = logging.getLogger(__name__)

_lock = threading.Lock()
_current: RunSummary | None = None


@dataclass
class RunSummary:
    started: float = field(default_factory=time.monotonic)
    stocks_ok: list[str] = field(default_factory=list)
    stocks_failed: list[str] = field(default_factory=list)
    no_prices: list[str] = field(default_factory=list)
    sections_failed: list[str] = field(default_factory=list)
    outlooks: Counter = field(default_factory=Counter)
    parts_failed: list[str] = field(default_factory=list)  # "ABC.ST: press releases"

    def text(self, now: float | None = None) -> str:
        elapsed = (time.monotonic() if now is None else now) - self.started
        total = len(self.stocks_ok) + len(self.stocks_failed)
        parts = [
            f"{total} stock{'s' if total != 1 else ''} in {elapsed:.1f} s",
            f"{len(self.stocks_ok)} built, {len(self.stocks_failed)} failed{_names(self.stocks_failed)}",
            f"no price data: {', '.join(self.no_prices) or 'none'}",
            f"overview sections failed: {', '.join(self.sections_failed) or 'none'}",
        ]
        if self.parts_failed:
            parts.append(f"parts left out: {', '.join(self.parts_failed)}")
        if self.outlooks:
            counts = ", ".join(f"{count} {kind}" for kind, count in sorted(self.outlooks.items()))
            parts.append(f"AI outlook: {counts}")
        return "Run summary: " + "; ".join(parts)


def _names(names: list[str]) -> str:
    return f" ({', '.join(names)})" if names else ""


@contextmanager
def tracking() -> Iterator[RunSummary]:
    """Record into a new summary for the duration of the block, then log it."""
    global _current
    summary = RunSummary()
    with _lock:
        previous, _current = _current, summary
    try:
        yield summary
    finally:
        with _lock:
            _current = previous
        log.info(summary.text())


def _update(action) -> None:
    with _lock:
        if _current is not None:
            action(_current)


def stock_done(ticker: str, ok: bool) -> None:
    _update(lambda s: (s.stocks_ok if ok else s.stocks_failed).append(ticker))


def no_prices(ticker: str) -> None:
    _update(lambda s: s.no_prices.append(ticker))


def section_failed(name: str) -> None:
    _update(lambda s: s.sections_failed.append(name))


def part_failed(ticker: str, part: str) -> None:
    """One part of a stock's section failed; the rest of the stock is in the report."""
    _update(lambda s: s.parts_failed.append(f"{ticker}: {part}"))


def problems() -> list[str]:
    """Everything recorded as failed so far, each once; empty outside a run."""
    with _lock:
        if _current is None:
            return []
        return list(dict.fromkeys(_current.stocks_failed + _current.sections_failed + _current.parts_failed))


def outlook(kind: str) -> None:
    """Where an outlook came from: model, cached, rule-based, fallback, unavailable..."""
    _update(lambda s: s.outlooks.update([kind]))
