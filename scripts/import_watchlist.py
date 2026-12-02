"""Seed the local watchlist with a sample set of Swedish stocks."""
from __future__ import annotations

from weekly_close.paths import DB_PATH
from weekly_close.storage import add_ticker, initialize_database

DEFAULT_TICKERS = [
    "BRAV.ST",
    "VOLCAR-B.ST",
    "INVE-B.ST",
    "PNDORA.CO",
    "SWEC-B.ST",
    "BTS-B.ST",
]


def bulk_add(db_path: str = str(DB_PATH), tickers: list[str] | None = None) -> None:
    conn = initialize_database(db_path)
    tickers = tickers or DEFAULT_TICKERS
    for t in tickers:
        add_ticker(conn, t)
        print(f"Added {t}")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="Bulk import tickers into The Weekly Close watchlist")
    p.add_argument("tickers", nargs="*", help="Tickers to add (overrides default list)")
    args = p.parse_args()

    tickers = args.tickers if args.tickers else None
    bulk_add(tickers=tickers)
