from __future__ import annotations
from db.database import add_watchlist_ticker, get_watchlist, remove_watchlist_ticker


def normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper()


def add_ticker(connection, ticker: str, name: str | None = None) -> None:
    ticker = normalize_ticker(ticker)
    if ticker:
        add_watchlist_ticker(connection, ticker, name)


def remove_ticker(connection, ticker: str) -> None:
    ticker = normalize_ticker(ticker)
    if ticker:
        remove_watchlist_ticker(connection, ticker)


def list_tickers(connection) -> list[tuple[str, str | None]]:
    return get_watchlist(connection)
