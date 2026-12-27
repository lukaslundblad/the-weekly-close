"""Interactive command-line menu."""
from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from weekly_close.certificates import use_system_certificates
from weekly_close.first_look import first_look_text
from weekly_close.llm.client import LLMUnavailableError, answer_question, check_llm, is_llm_enabled
from weekly_close.paths import DB_PATH, OUTPUT_DIR
from weekly_close.report.builder import (
    LEGACY_REPORT_FILE_PREFIX,
    REPORT_FILE_PREFIX,
    generate_weekly_report,
)
from weekly_close.report.render import report_audience
from weekly_close.storage import initialize_database
from weekly_close.web.site import open_edition
from weekly_close.watchlist import add_to_watchlist, load_watchlist, remove_from_watchlist, search_stocks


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
        "2) Add a stock (ticker or company name)\n"
        "3) Remove a stock\n"
        "4) Generate report (opens it in your browser)\n"
        "5) Open the latest report in your browser\n"
        "6) Ask a question about the current report\n"
        "7) Quit\n"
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

    include_outlook_input = input("Include AI outlook section? (y/N): ").strip().lower()
    include_outlook = include_outlook_input == "y"

    print("Generating report... this may take a moment.")
    report_path = generate_weekly_report(connection, tickers, include_outlook=include_outlook)
    print(f"\nReport written to: {report_path}")
    open_in_browser(Path(report_path))


def open_in_browser(report_path: Path | None = None, audience: str | None = None) -> int:
    """Put a report (default: the newest) into the web edition and open it in the browser."""
    report_path = report_path or find_latest_report()
    if report_path is None:
        print("No report yet. Generate one first.", file=sys.stderr)
        return 1
    page = open_edition(Path(report_path).with_suffix(".json"), audience=report_audience(audience))
    if page is None:
        print("No report yet. Generate one first.", file=sys.stderr)
        return 1
    print(f"Opened {page} in your browser.", file=sys.stderr)
    return 0


def interactive_ask_question(connection: sqlite3.Connection) -> None:
    tickers = watchlist_tickers(connection)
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
        include_outlook = input("Include the AI outlook in the new report? (y/N): ").strip().lower() == "y"
        print("Building report context... this may take a moment.")
        report_path = generate_weekly_report(connection, tickers, include_outlook=include_outlook)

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
            open_in_browser()
        elif choice == "6":
            interactive_ask_question(connection)
        elif choice == "7":
            print("Goodbye.")
            break
        else:
            print("Invalid choice. Please select 1-7.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="weekly-close",
        description="Weekly market briefing for a personal watchlist. Without a command, opens the interactive menu.",
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    report = commands.add_parser("report", help="generate a report and print its path")
    report.add_argument(
        "--outlook",
        # --forecast / --no-forecast still work, for scripts written before the rename.
        "--forecast",
        dest="outlook",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="include the AI outlook section (rule-based when no LLM is configured)",
    )
    report.add_argument(
        "--beginner",
        action="store_true",
        help="beginner mode: plain-language notes under each stock and a word list (or WEEKLY_CLOSE_AUDIENCE=beginner)",
    )
    report.add_argument(
        "--open",
        action="store_true",
        help="add the report to the web edition and open it in your browser",
    )
    report.add_argument(
        "--tickers",
        nargs="+",
        metavar="TICKER",
        help="report on these tickers instead of the watchlist",
    )

    commands.add_parser("open", help="open the newest report's web page in your browser")
    commands.add_parser("check-ai", help="check that the Gemini key works")
    commands.add_parser("list", help="show the watchlist")

    look = commands.add_parser("look", help="print a stock's last years, before or after adding it")
    look.add_argument("ticker", help="Yahoo Finance symbol, e.g. VOLV-B.ST")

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
            tickers = watchlist_tickers(connection)
        if not tickers:
            print("Watchlist is empty. Add a ticker first: weekly-close add VOLV-B.ST", file=sys.stderr)
            return 1
        print(f"Generating report for {len(tickers)} stock(s)...", file=sys.stderr)
        # Only the report path goes to stdout, so scripts can capture it.
        options = {"audience": "beginner"} if args.beginner else {}
        path = generate_weekly_report(connection, tickers, include_outlook=args.outlook, **options)
        print(path)
        if args.open:
            return open_in_browser(Path(path), "beginner" if args.beginner else None)
        return 0
    if args.command == "open":
        return open_in_browser()
    if args.command == "check-ai":
        works, message = check_llm()
        print(message)
        return 0 if works else 1
    if args.command == "list":
        for entry in load_watchlist(connection=connection):
            print(f"{entry.ticker}\t{entry.name}" if entry.name else entry.ticker)
        return 0
    if args.command == "look":
        text = first_look_text(args.ticker.strip().upper())
        if text is None:
            print(f"Yahoo Finance has nothing about {args.ticker.strip().upper()}.", file=sys.stderr)
            return 1
        print(text)
        return 0
    if args.command == "add":
        load_watchlist(connection=connection)
        add_to_watchlist(args.ticker, args.name)
        print(f"Added {args.ticker.strip().upper()} to watchlist.")
        return 0
    if args.command == "remove":
        load_watchlist(connection=connection)
        remove_from_watchlist(args.ticker)
        print(f"Removed {args.ticker.strip().upper()} from watchlist.")
        return 0
    raise ValueError(f"unknown command {args.command!r}")


def configure_logging() -> None:
    """Warnings and the run summary go to stderr; stdout stays for results.

    Only this package logs at INFO; other libraries (yfinance, urllib3) are
    kept at WARNING so their chatter doesn't drown the summary.
    """
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    logging.getLogger("weekly_close").setLevel(logging.INFO)


def run(argv: list[str] | None = None) -> None:
    """Entry point for the `weekly-close` command."""
    args = build_parser().parse_args(argv)
    configure_logging()
    use_system_certificates()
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

