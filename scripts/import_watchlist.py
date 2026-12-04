"""Seed the watchlist file with a sample set of Nordic stocks."""
from __future__ import annotations

from weekly_close.watchlist import add_to_watchlist

DEFAULT_TICKERS = [
    "BRAV.ST",
    "VOLCAR-B.ST",
    "INVE-B.ST",
    "PNDORA.CO",
    "SWEC-B.ST",
    "BTS-B.ST",
]


def bulk_add(tickers: list[str] | None = None) -> None:
    for ticker in tickers or DEFAULT_TICKERS:
        entry = add_to_watchlist(ticker)
        print(f"Added {entry.ticker}")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="Bulk import tickers into The Weekly Close watchlist (watchlist.txt)")
    p.add_argument("tickers", nargs="*", help="Tickers to add (overrides default list)")
    args = p.parse_args()
    bulk_add(args.tickers or None)
