"""File locations, relative to the directory the app is run from."""
from __future__ import annotations

from pathlib import Path

# Local database with the watchlist and saved report text (gitignored).
DB_PATH = Path("bot_data.db")

# Everything the app generates: reports, charts and error logs (gitignored).
OUTPUT_DIR = Path("output")
GRAPHS_DIR = OUTPUT_DIR / "graphs"
LLM_ERROR_LOG = OUTPUT_DIR / "llm_last_error.txt"

# The watchlist: one Yahoo Finance ticker per line, optional name after it.
WATCHLIST_PATH = Path("watchlist.txt")
