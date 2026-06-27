from __future__ import annotations
import sys
from pathlib import Path

# Make sure this script runs with project root on sys.path
ROOT = Path(__file__).resolve().parents[1]
import sqlite3
sys.path.insert(0, str(ROOT))

from db.database import initialize_database
from helpers.watchlist import add_ticker

DEFAULT_TICKERS = [
    "BRAV.ST",
    "VOLCAR-B.ST",
    "INVE-B.ST",
    "PNDORA.CO",
    "SWEC-B.ST",
    "BTS-B.ST",
]


def bulk_add(db_path: str = "bot_data.db", tickers: list[str] | None = None) -> None:
    conn = initialize_database(db_path)
    tickers = tickers or DEFAULT_TICKERS
    for t in tickers:
        add_ticker(conn, t)
        print(f"Added {t}")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="Bulk import tickers into StrattonOakbot watchlist")
    p.add_argument("tickers", nargs="*", help="Tickers to add (overrides default list)")
    args = p.parse_args()

    tickers = args.tickers if args.tickers else None
    bulk_add(tickers=tickers)
