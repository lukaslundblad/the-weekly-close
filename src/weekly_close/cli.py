"""Interactive command-line menu."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from weekly_close.llm.client import LLMUnavailableError, answer_question, is_llm_enabled
from weekly_close.paths import DB_PATH, OUTPUT_DIR
from weekly_close.report.builder import generate_daily_report
from weekly_close.storage import initialize_database
from weekly_close.watchlist import add_to_watchlist, load_watchlist, remove_from_watchlist, search_stocks


def find_latest_report(reports_dir: Path = OUTPUT_DIR) -> Path | None:
    """Most recently written report file, if any."""
    reports = sorted(reports_dir.glob("daily_report_*.md"), key=lambda p: p.stat().st_mtime)
    return reports[-1] if reports else None


def prompt_menu() -> str:
    return (
        "\nThe Weekly Close menu:\n"
        "1) List watchlist\n"
        "2) Add a stock (ticker or company name)\n"
        "3) Remove a stock\n"
        "4) Generate daily report\n"
        "5) Ask a question about the current report\n"
        "6) Quit\n"
        "Choose an option: "
    )


def watchlist_tickers(connection: sqlite3.Connection) -> list[str]:
    return [entry.ticker for entry in load_watchlist(connection=connection)]


def interactive_add_ticker(connection: sqlite3.Connection) -> None:
    query = input("Ticker or company name (e.g. SWEC-B.ST or Sweco): ").strip()
    if not query:
        print("Nothing entered.")
        return
    load_watchlist(connection=connection)  # moves an old database watchlist to the file first

    matches = search_stocks(query)
    exact = next((m for m in matches if m.ticker.upper() == query.upper()), None)
    if exact:
        choice = exact
    elif matches:
        print("Matches (Nordic exchanges first):")
        for number, match in enumerate(matches, 1):
            print(f"  {number}) {match.ticker:<12} {match.name} [{match.exchange}]")
        picked = input("Number to add (Enter to cancel): ").strip()
        if not picked.isdigit() or not 1 <= int(picked) <= len(matches):
            print("Nothing added.")
            return
        choice = matches[int(picked) - 1]
    else:
        # Search can be down, or the symbol unknown to it: add as typed.
        print(f"No matches found; adding {query.upper()} as a ticker.")
        entry = add_to_watchlist(query)
        print(f"Added {entry.ticker} to watchlist.")
        return

    entry = add_to_watchlist(choice.ticker, choice.name)
    print(f"Added {entry.ticker} ({entry.name}) to watchlist.")


def interactive_remove_ticker(connection: sqlite3.Connection) -> None:
    load_watchlist(connection=connection)
    ticker = input("Ticker to remove: ").strip().upper()
    if not ticker:
        print("No ticker entered.")
    elif remove_from_watchlist(ticker):
        print(f"Removed {ticker} from watchlist.")
    else:
        print(f"{ticker} is not on the watchlist.")


def interactive_generate_report(connection: sqlite3.Connection) -> None:
    tickers = watchlist_tickers(connection)
    if not tickers:
        print("Watchlist is empty. Add a ticker first.")
        return

    include_forecast_input = input("Include AI forecast section? (y/N): ").strip().lower()
    include_forecast = include_forecast_input == "y"

    print("Generating daily report... this may take a moment.")
    report_path = generate_daily_report(connection, tickers, include_forecast=include_forecast)
    print(f"\nDaily report written to: {report_path}")
    print("Open the markdown file for the full formatted report.")


def interactive_ask_question(connection: sqlite3.Connection) -> None:
    tickers = watchlist_tickers(connection)
    if not tickers:
        print("Watchlist is empty. Add a ticker first.")
        return

    if not is_llm_enabled():
        print("LLM integration is not configured. Set GOOGLE_API_KEY to enable AI Q&A.")
        return

    question = input("Enter your question about the report: ").strip()
    if not question:
        print("No question entered.")
        return

    report_path = find_latest_report()
    if report_path is not None:
        created = datetime.fromtimestamp(report_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        reuse = input(f"Use the latest report ({created})? (Y/n): ").strip().lower()
        if reuse == "n":
            report_path = None

    if report_path is None:
        include_forecast = input("Include the AI forecast in the new report? (y/N): ").strip().lower() == "y"
        print("Building report context... this may take a moment.")
        report_path = generate_daily_report(connection, tickers, include_forecast=include_forecast)

    try:
        report_text = Path(report_path).read_text(encoding="utf-8")
    except Exception as exc:
        print(f"Failed to read generated report: {exc}")
        return

    try:
        answer = answer_question(question, report_text)
        print("\nAI answer:\n")
        print(answer)
    except LLMUnavailableError as exc:
        print(f"AI Q&A unavailable: {exc}")


def main() -> None:
    connection = initialize_database(DB_PATH)
    while True:
        choice = input(prompt_menu()).strip()
        if choice == "1":
            entries = load_watchlist(connection=connection)
            if not entries:
                print("Watchlist is empty.")
            else:
                print("Current watchlist:")
                for entry in entries:
                    print(f"- {entry.ticker} {f'({entry.name})' if entry.name else ''}")
        elif choice == "2":
            interactive_add_ticker(connection)
        elif choice == "3":
            interactive_remove_ticker(connection)
        elif choice == "4":
            interactive_generate_report(connection)
        elif choice == "5":
            interactive_ask_question(connection)
        elif choice == "6":
            print("Goodbye.")
            break
        else:
            print("Invalid choice. Please select 1-6.")


def run() -> None:
    """Entry point for the `weekly-close` command."""
    print("The Weekly Close. Welcome back.")
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        # Ctrl+C or closed input: exit quietly instead of printing a traceback.
        print("\nGoodbye.")


if __name__ == "__main__":
    run()

