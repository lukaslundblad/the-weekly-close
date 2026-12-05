"""Reuse an AI answer for an identical prompt, to spare the free-tier quota.

The forecast prompt contains the stock's numbers, so it only repeats when
nothing changed: typically when a report is generated again on a weekend or
evening, when prices are frozen. Answers are kept for 24 hours in a small
JSON file next to the reports (``output/llm_cache.json``, gitignored).
Only real model answers are stored, never the rule-based fallback.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path

from weekly_close.paths import OUTPUT_DIR

CACHE_PATH = OUTPUT_DIR / "llm_cache.json"
MAX_AGE_SECONDS = 24 * 60 * 60
# Setting this to 1 turns the cache off, e.g. while changing the prompt.
DISABLE_VARIABLE = "WEEKLY_CLOSE_NO_LLM_CACHE"


def _enabled() -> bool:
    return os.getenv(DISABLE_VARIABLE) != "1"


def prompt_key(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get_cached(prompt: str, path: Path | None = None, now: float | None = None) -> str | None:
    """The stored answer for this exact prompt, if it is fresh enough."""
    if not _enabled():
        return None
    entry = _load(path or CACHE_PATH).get(prompt_key(prompt))
    if not isinstance(entry, dict):
        return None
    now = time.time() if now is None else now
    try:
        if now - float(entry["saved_at"]) > MAX_AGE_SECONDS:
            return None
        return str(entry["answer"])
    except (KeyError, TypeError, ValueError):
        return None


# Stocks are built in parallel; without this, two answers saved at the same
# time could each rewrite the file without the other's entry.
_store_lock = threading.Lock()


def store(prompt: str, answer: str, path: Path | None = None, now: float | None = None) -> None:
    """Save an answer; expired entries are dropped. Never raises."""
    if not _enabled() or not answer:
        return
    with _store_lock:
        _store(prompt, answer, path, now)


def _store(prompt: str, answer: str, path: Path | None, now: float | None) -> None:
    path = path or CACHE_PATH
    now = time.time() if now is None else now
    try:
        data = {
            key: entry
            for key, entry in _load(path).items()
            if isinstance(entry, dict) and now - float(entry.get("saved_at", 0)) <= MAX_AGE_SECONDS
        }
        data[prompt_key(prompt)] = {"saved_at": now, "answer": answer}
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(temp_name, path)
    except (OSError, TypeError, ValueError):
        # A cache that can't be written only costs a repeat call next time.
        pass
