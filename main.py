import sqlite3
from db.database import initialize_database
from reports.report_generator import generate_daily_report
from helpers.watchlist import add_ticker, list_tickers, remove_ticker


DB_PATH = "bot_data.db"


def prompt_menu() -> str:
    return (
        "\nStrattonOakbot main menu:\n"
        "1) List watchlist\n"
        "2) Add ticker\n"
        "3) Remove ticker\n"
        "4) Generate daily report\n"
        "5) Quit\n"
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

    print("Generating daily report... this may take a moment.")
    report_path = generate_daily_report(connection, tickers, include_forecast=include_forecast)
    print(f"\nDaily report written to: {report_path}")
    print("Open the markdown file for the full formatted report.")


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
            print("Goodbye.")
            break
        else:
            print("Invalid choice. Please select 1-5.")


if __name__ == "__main__":
    print("StrattonOakbot is awake. Welcome back.")
    main()

