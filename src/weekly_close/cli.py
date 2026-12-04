"""Interactive command-line menu."""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from weekly_close.llm.client import LLMUnavailableError, answer_question, is_llm_enabled
from weekly_close.paths import DB_PATH, OUTPUT_DIR
from weekly_close.report.builder import (
    LEGACY_REPORT_FILE_PREFIX,
    REPORT_FILE_PREFIX,
    generate_daily_report,
)
from weekly_close.storage import add_ticker, initialize_database, list_tickers, remove_ticker


def find_latest_report(reports_dir: Path = OUTPUT_DIR) -> Path | None:
    """Most recently written report file, if any."""
    reports = [
        path
        for prefix in (REPORT_FILE_PREFIX, LEGACY_REPORT_FILE_PREFIX)
        for path in reports_dir.glob(f"{prefix}*.md")
    ]
    reports.sort(key=lambda p: p.stat().st_mtime)
    return reports[-1] if reports else None


def prompt_menu() -> str:
    return (
        "\nThe Weekly Close menu:\n"
        "1) List watchlist\n"
        "2) Add ticker\n"
        "3) Remove ticker\n"
        "4) Generate report\n"
        "5) Ask a question about the current report\n"
        "6) Quit\n"
        "Choose an option: "
    )


def interactive_add_ticker(connection: sqlite3.Connection) -> None:
    ticker = input("Enter ticker to add (e.g. BRAV-B.ST): ").strip().upper()
    if ticker:
        name = input("Optional name for the ticker: ").strip() or None
        add_ticker(connection, ticker, name)
        print(f"Added {ticker} to watchlist.")
    else:
        print("No ticker entered.")


def interactive_remove_ticker(connection: sqlite3.Connection) -> None:
    ticker = input("Enter ticker to remove: ").strip().upper()
    if ticker:
        remove_ticker(connection, ticker)
        print(f"Removed {ticker} from watchlist.")
    else:
        print("No ticker entered.")


def interactive_generate_report(connection: sqlite3.Connection) -> None:
    tickers = [ticker for ticker, _ in list_tickers(connection)]
    if not tickers:
        print("Watchlist is empty. Add a ticker first.")
        return

    include_forecast_input = input("Include AI forecast section? (y/N): ").strip().lower()
    include_forecast = include_forecast_input == "y"

    print("Generating report... this may take a moment.")
    report_path = generate_daily_report(connection, tickers, include_forecast=include_forecast)
    print(f"\nReport written to: {report_path}")
    print("Open the markdown file for the full formatted report.")


def interactive_ask_question(connection: sqlite3.Connection) -> None:
    tickers = [ticker for ticker, _ in list_tickers(connection)]
    if not tickers:
        print("Watchlist is empty. Add a ticker first.")
        return

    if not is_llm_enabled():
        print(
            "LLM integration is not configured. Set GOOGLE_API_KEY "
            "(and leave LLM_PROVIDER unset or set to gemini) to enable AI Q&A."
        )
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
            tickers = list_tickers(connection)
            if not tickers:
                print("Watchlist is empty.")
            else:
                print("Current watchlist:")
                for ticker, name in tickers:
                    print(f"- {ticker} {f'({name})' if name else ''}")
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="weekly-close",
        description="Weekly market briefing for a personal watchlist. Without a command, opens the interactive menu.",
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    report = commands.add_parser("report", help="generate a report and print its path")
    report.add_argument(
        "--forecast",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="include the AI forecast section (rule-based when no LLM is configured)",
    )
    report.add_argument(
        "--tickers",
        nargs="+",
        metavar="TICKER",
        help="report on these tickers instead of the watchlist",
    )

    commands.add_parser("list", help="show the watchlist")

    add = commands.add_parser("add", help="add a ticker to the watchlist")
    add.add_argument("ticker", help="Yahoo Finance symbol, e.g. VOLV-B.ST")
    add.add_argument("--name", help="optional display name")

    remove = commands.add_parser("remove", help="remove a ticker from the watchlist")
    remove.add_argument("ticker")
    return parser


def run_command(args: argparse.Namespace, connection: sqlite3.Connection) -> int:
    """Run one non-interactive command; returns the process exit code."""
    if args.command == "report":
        if args.tickers:
            tickers = [ticker.strip().upper() for ticker in args.tickers]
        else:
            tickers = [ticker for ticker, _ in list_tickers(connection)]
        if not tickers:
            print("Watchlist is empty. Add a ticker first: weekly-close add VOLV-B.ST", file=sys.stderr)
            return 1
        print(f"Generating report for {len(tickers)} stock(s)...", file=sys.stderr)
        # Only the report path goes to stdout, so scripts can capture it.
        print(generate_daily_report(connection, tickers, include_forecast=args.forecast))
        return 0
    if args.command == "list":
        for ticker, name in list_tickers(connection):
            print(f"{ticker}\t{name}" if name else ticker)
        return 0
    if args.command == "add":
        add_ticker(connection, args.ticker, args.name)
        print(f"Added {args.ticker.strip().upper()} to watchlist.")
        return 0
    if args.command == "remove":
        remove_ticker(connection, args.ticker)
        print(f"Removed {args.ticker.strip().upper()} from watchlist.")
        return 0
    raise ValueError(f"unknown command {args.command!r}")


def run(argv: list[str] | None = None) -> None:
    """Entry point for the `weekly-close` command."""
    args = build_parser().parse_args(argv)
    if args.command:
        connection = initialize_database(DB_PATH)
        try:
            code = run_command(args, connection)
        finally:
            connection.close()
        sys.exit(code)

    print("The Weekly Close. Welcome back.")
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        # Ctrl+C or closed input: exit quietly instead of printing a traceback.
        print("\nGoodbye.")


if __name__ == "__main__":
    run()

