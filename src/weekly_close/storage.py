"""SQLite storage for the watchlist and generated reports."""
from __future__ import annotations
import sqlite3
from pathlib import Path

from weekly_close.paths import DB_PATH

DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlist (
    ticker TEXT PRIMARY KEY,
    name TEXT,
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    content TEXT
);

CREATE TABLE IF NOT EXISTS report_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    file_path TEXT UNIQUE,
    description TEXT,
    content TEXT
);
"""


def initialize_database(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.executescript(DB_SCHEMA)
    connection.commit()
    return connection


def add_watchlist_ticker(connection: sqlite3.Connection, ticker: str, name: str | None = None) -> None:
    with connection:
        connection.execute(
            "INSERT OR IGNORE INTO watchlist (ticker, name) VALUES (?, ?)",
            (ticker, name),
        )


def remove_watchlist_ticker(connection: sqlite3.Connection, ticker: str) -> None:
    with connection:
        connection.execute(
            "DELETE FROM watchlist WHERE ticker = ?",
            (ticker,),
        )


def get_watchlist(connection: sqlite3.Connection) -> list[tuple[str, str | None]]:
    cursor = connection.execute(
        "SELECT ticker, name FROM watchlist ORDER BY ticker"
    )
    return [(row[0], row[1]) for row in cursor.fetchall()]


def normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper()


def add_ticker(connection: sqlite3.Connection, ticker: str, name: str | None = None) -> None:
    """Add a ticker to the watchlist (normalized; empty input is ignored)."""
    ticker = normalize_ticker(ticker)
    if ticker:
        add_watchlist_ticker(connection, ticker, name)


def remove_ticker(connection: sqlite3.Connection, ticker: str) -> None:
    ticker = normalize_ticker(ticker)
    if ticker:
        remove_watchlist_ticker(connection, ticker)


def list_tickers(connection: sqlite3.Connection) -> list[tuple[str, str | None]]:
    return get_watchlist(connection)


def save_report(connection: sqlite3.Connection, ticker: str, content: str) -> None:
    with connection:
        connection.execute(
            "INSERT INTO reports (ticker, content) VALUES (?, ?)",
            (ticker, content),
        )


def save_report_file(connection: sqlite3.Connection, file_path: str, content: str, description: str | None = None) -> None:
    with connection:
        connection.execute(
            "INSERT OR IGNORE INTO report_files (file_path, description, content) VALUES (?, ?, ?)",
            (file_path, description, content),
        )


def get_latest_report(connection: sqlite3.Connection, ticker: str) -> str | None:
    cursor = connection.execute(
        "SELECT content FROM reports WHERE ticker = ? ORDER BY generated_at DESC, id DESC LIMIT 1",
        (ticker,),
    )
    row = cursor.fetchone()
    return row[0] if row else None


def get_reports(connection: sqlite3.Connection, limit: int = 10) -> list[tuple[int, str, str, str]]:
    cursor = connection.execute(
        "SELECT id, ticker, generated_at, content FROM reports ORDER BY generated_at DESC, id DESC LIMIT ?",
        (limit,),
    )
    return [(row[0], row[1], row[2], row[3]) for row in cursor.fetchall()]


def get_report_files(connection: sqlite3.Connection, limit: int = 10) -> list[tuple[int, str, str, str | None, str]]:
    cursor = connection.execute(
        "SELECT id, file_path, generated_at, description, content FROM report_files ORDER BY generated_at DESC, id DESC LIMIT ?",
        (limit,),
    )
    return [(row[0], row[1], row[2], row[3], row[4]) for row in cursor.fetchall()]
