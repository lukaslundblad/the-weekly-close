"""Email on the day a stock on the watchlist reports its results.

The weekly report can be days late with a quarterly report. This runs on
weekday evenings and sends one email per report: the key numbers against last
year and against what analysts expected, and what the share price did.

- **Expectations** are saved on the evenings before the report, in
  ``results_day.json`` next to the seen-news file, because Yahoo replaces them
  with the next quarter's as soon as the company has reported.
- **The numbers** come from Yahoo's quarterly statements and, when the company
  publishes on Cision or has its own page in ``news/company_pages.py``, from the
  figures at the top of its press release. The
  email goes out when either is there, which can be an evening or two after the
  report. A quarter counts as the reported one when it ended at most
  ``QUARTER_AGE_DAYS`` before the report: the quarter before it is older.
- **The price reaction** is the close on the day of the report against the
  close before it, next to the local index. American companies often report
  after the close, so for them it includes the day after.

Uses the email settings of ``email_delivery.py``. Run it with
``python -m weekly_close.results_day [--dry-run]``; ``--dry-run`` writes the
email to ``output/results_day.eml`` and remembers nothing, and
``--preview SECU-B.ST 2026-10-23`` does the same for an earlier report.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pandas as pd

from weekly_close import yahoo
from weekly_close.certificates import use_system_certificates
from weekly_close.company_data import fetch_earnings_calendar
from weekly_close.email_delivery import (
    EmailConfigError,
    EmailSendError,
    EmailSettings,
    send_email,
    settings_from_env,
    web_url_from_env,
)
from weekly_close.fundamentals import NET_INCOME_ROWS, OPERATING_INCOME_ROWS, REVENUE_ROWS, statement_values
from weekly_close.news.cision import company_search_name, fetch_company_press_releases, fetch_key_figures
from weekly_close.news.company_pages import fetch_company_page_releases
from weekly_close.news.yahoo_press import fetch_yahoo_press_releases
from weekly_close.paths import OUTPUT_DIR
from weekly_close.report.render import render_results_html, render_results_text
from weekly_close.report.results import Figure, Reaction, Results, headline
from weekly_close.sectors import classify
from weekly_close.seen_news import state_path as seen_news_path
from weekly_close.watchlist import Entry, load_watchlist

log = logging.getLogger(__name__)

STATE_NAME = "results_day.json"
STATE_VERSION = 1
# Nordic companies report at most two to three months after the quarter, and
# the quarter before that one ended at least three months earlier still.
QUARTER_AGE_DAYS = 92
# A report date that moves by less than this is the same report, moved.
SAME_REPORT_DAYS = 45
# Evenings to wait for numbers when there is only a press release without figures.
RELEASE_WAIT_DAYS = 3
# After this the date was wrong or Yahoo has no numbers; the weekly report covers the rest.
GIVE_UP_DAYS = 7
RELEASES_READ = 40
# The local index by ticker suffix, and how the email names it. "" is the United States.
INDEXES = {
    "ST": ("^OMX", "the Stockholm index"),
    "OL": ("OSEBX.OL", "the Oslo index"),
    "CO": ("^OMXC25", "the Copenhagen index"),
    "HE": ("^OMXH25", "the Helsinki index"),
    "": ("^GSPC", "the S&P 500"),
}


class ResultsError(Exception):
    """The check could not be made; says why."""


@dataclass
class Expected:
    """What was known before the report: the day, and the analysts' estimates."""

    day: str
    eps: float | None = None
    eps_year_ago: float | None = None
    revenue: float | None = None
    revenue_year_ago: float | None = None


@dataclass
class State:
    expected: dict[str, Expected] = field(default_factory=dict)  # ticker -> the coming report
    reported: dict[str, str] = field(default_factory=dict)  # ticker -> day of the last report handled


def results_state_path() -> Path:
    return seen_news_path().parent / STATE_NAME


def _iso_day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def load_state(path: Path) -> State:
    """What earlier runs saved; empty when there is no usable state."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return State()
    if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
        return State()
    expected, reported = data.get("expected"), data.get("reported")
    state = State()
    for ticker, saved in (expected.items() if isinstance(expected, dict) else ()):
        if isinstance(saved, dict) and _iso_day(saved.get("day")):
            numbers = {key: _number(saved.get(key)) for key in Expected.__dataclass_fields__ if key != "day"}
            state.expected[ticker] = Expected(day=saved["day"], **numbers)
    for ticker, day in (reported.items() if isinstance(reported, dict) else ()):
        if _iso_day(day):
            state.reported[ticker] = day
    return state


def save_state(path: Path, state: State) -> None:
    data = {
        "version": STATE_VERSION,
        "expected": {ticker: asdict(expected) for ticker, expected in state.expected.items()},
        "reported": state.reported,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def _read(ticker: str, name: str) -> pd.DataFrame | None:
    """One of yfinance's tables, or None when Yahoo has none or fails."""
    try:
        frame = getattr(yahoo.ticker(ticker), name)
    except Exception as exc:  # yfinance raises on unknown symbols and network errors
        log.debug("%s: %s unavailable: %r", ticker, name, exc)
        return None
    return frame if isinstance(frame, pd.DataFrame) and not frame.empty else None


def report_day(ticker: str) -> date | None:
    """The day of the next report, or of the latest until Yahoo moves on."""
    calendar = fetch_earnings_calendar(ticker)
    return _iso_day(calendar[0].get("Earnings Date")) if calendar else None


def _cell(frame: pd.DataFrame | None, row: Any, column: str) -> float | None:
    if frame is None or row not in frame.index or column not in frame.columns:
        return None
    value = frame.loc[row, column]
    return _number(value.iloc[0] if isinstance(value, pd.Series) else value)


def fetch_expected(ticker: str, day: date) -> Expected:
    """The analysts' estimates for the quarter about to be reported."""
    earnings, revenue = _read(ticker, "earnings_estimate"), _read(ticker, "revenue_estimate")
    return Expected(
        day=day.isoformat(),
        eps=_cell(earnings, "0q", "avg"),
        eps_year_ago=_cell(earnings, "0q", "yearAgoEps"),
        # Yahoo writes 0 when no analyst follows the sales.
        revenue=_cell(revenue, "0q", "avg") or None,
        revenue_year_ago=_cell(revenue, "0q", "yearAgoRevenue") or None,
    )


def _quarters(values: Any) -> list[tuple[date, Any]]:
    """Quarter ends as dates with their original label, newest first."""
    dated = [(day, value) for value in values if (day := _iso_day(value))]
    return sorted(dated, key=lambda pair: pair[0], reverse=True)


def _reported_quarter(quarters: list[tuple[date, Any]], day: date) -> tuple[date, Any] | None:
    return next((q for q in quarters if timedelta(0) <= day - q[0] <= timedelta(days=QUARTER_AGE_DAYS)), None)


def _year_before(quarters: list[tuple[date, Any]], quarter: date) -> Any | None:
    # Within ten days: some companies end their quarters on a weekday.
    return next((label for end, label in quarters if abs((quarter - end).days - 365) <= 10), None)


def figures_from(
    statement: pd.DataFrame | None, history: pd.DataFrame | None, expected: Expected, day: date
) -> tuple[date | None, list[Figure]]:
    """The reported quarter's end and its key numbers; no figures when Yahoo doesn't have it yet."""
    figures: list[Figure] = []
    ended = None
    quarters = _quarters(statement.columns) if statement is not None else []
    current = _reported_quarter(quarters, day)
    if statement is not None and current is not None:
        ended, label = current
        before = _year_before(quarters, ended)
        for key, title, rows in (
            ("sales", "Sales", REVENUE_ROWS),
            ("operating_profit", "Operating profit", OPERATING_INCOME_ROWS),
            ("net_profit", "Net profit", NET_INCOME_ROWS),
        ):
            now = next(iter(statement_values(statement[[label]], rows)), None)
            if now is None:
                continue
            then = next(iter(statement_values(statement[[before]], rows)), None) if before is not None else None
            if key == "sales":
                then = then or expected.revenue_year_ago
            figures.append(Figure(key, title, now, then, expected.revenue if key == "sales" else None))
    history_quarters = _quarters(history.index) if history is not None else []
    current = _reported_quarter(history_quarters, day)
    if history is not None and current is not None and (eps := _cell(history, current[1], "epsActual")) is not None:
        ended = ended or current[0]
        before = _year_before(history_quarters, current[0])
        then = _cell(history, before, "epsActual") if before is not None else None
        # The estimate Yahoo keeps with the outcome is the last one before the report.
        estimate = _cell(history, current[1], "epsEstimate")
        figures.append(Figure(
            "eps", "Earnings per share", eps,
            then if then is not None else expected.eps_year_ago,
            estimate if estimate is not None else expected.eps,
        ))
    return ended, figures


def reaction_from(closes: pd.Series | None, index: pd.Series | None, day: date, after_close: bool) -> Reaction | None:
    """The share's move from the close before the report; None until the report day has a close."""

    def move(series: pd.Series | None, last: date | None = None) -> tuple[float, date] | None:
        if series is None:
            return None
        days = [(stamp.date(), float(value)) for stamp, value in series.dropna().items() if value]
        before = [value for d, value in days if d < day]
        since = [(d, value) for d, value in days if d >= day and (last is None or d <= last)]
        if not before or not since:
            return None
        end = since[-1] if last is not None else since[min(1 if after_close else 0, len(since) - 1)]
        return end[1] / before[-1] - 1, end[0]

    share = move(closes)
    if share is None:
        return None
    market = move(index, last=share[1])
    return Reaction(change=share[0], index_change=market[0] if market else None, days=2 if share[1] > day and after_close else 1)


def _closes(ticker: str, day: date) -> pd.Series | None:
    try:
        history = yahoo.ticker(ticker).history(start=day - timedelta(days=14), end=day + timedelta(days=14))
    except Exception as exc:  # yfinance raises on unknown symbols and network errors
        log.warning("%s: prices unavailable: %r", ticker, exc)
        return None
    return history["Close"] if isinstance(history, pd.DataFrame) and "Close" in history and len(history) else None


def _suffix(ticker: str) -> str:
    return ticker.rpartition(".")[2].upper() if "." in ticker else ""


def find_release(ticker: str, name: str | None, day: date) -> dict[str, Any] | None:
    """The company's press release with the report, from Cision, its own page or Yahoo's newswires."""
    if not name:
        return None
    for fetch in (
        lambda: fetch_company_press_releases(name, ticker=ticker, max_items=RELEASES_READ, fetch_content=False),
        lambda: fetch_company_page_releases(ticker, max_items=RELEASES_READ),
        lambda: fetch_yahoo_press_releases(name, ticker, max_items=RELEASES_READ),
    ):
        try:
            releases = fetch()
        except Exception as exc:
            log.warning("%s: press releases unavailable: %r", ticker, exc)
            continue
        # Some companies send it the evening before the day in the calendar.
        for sent in (day, day - timedelta(days=1)):
            for release in releases:
                if release.get("type") == "FinancialReport" and str(release.get("pubDate"))[:10] == sent.isoformat():
                    return release
    return None


def collect(entry: Entry, expected: Expected, today: date) -> Results | None:
    """Everything the email says about one report; None while there is too little to say."""
    ticker, day = entry.ticker, date.fromisoformat(expected.day)
    after_close = _suffix(ticker) == ""
    if after_close and today <= day:
        return None  # it may not have reported yet, and the market has not answered
    info = yahoo.info(ticker) or yahoo.chart_info(ticker)
    full_name = info.get("longName") or info.get("shortName")
    name = entry.name or company_search_name(full_name) or ticker
    ended, figures = figures_from(_read(ticker, "quarterly_income_stmt"), _read(ticker, "earnings_history"), expected, day)
    release = find_release(ticker, company_search_name(full_name) or entry.name, day)
    link = (release or {}).get("link") or None
    quoted = fetch_key_figures(link) if link and "yahoo.com" not in link else []
    if not figures and not quoted and not (release and (today - day).days >= RELEASE_WAIT_DAYS):
        return None
    investment_company = classify(ticker, info.get("sector"), info.get("industry")) == "investment"
    if investment_company:
        # What Yahoo calls their sales is mostly the subsidiaries', and says little about the quarter.
        figures = [figure for figure in figures if figure.key != "sales"]
    symbol, index_name = INDEXES.get(_suffix(ticker), (None, None))
    closes = _closes(ticker, day)
    return Results(
        ticker=ticker,
        name=name,
        day=expected.day,
        quarter_end=ended.isoformat() if ended else None,
        currency=info.get("financialCurrency") or info.get("currency"),
        figures=figures,
        expected_sales=None if investment_company else expected.revenue,
        expected_eps=expected.eps,
        reaction=reaction_from(closes, _closes(symbol, day) if symbol else None, day, after_close),
        index_name=index_name,
        price=float(closes.dropna().iloc[-1]) if closes is not None and len(closes.dropna()) else None,
        price_currency=info.get("currency"),
        quoted=quoted,
        release_title=(release or {}).get("title"),
        release_link=link,
        investment_company=investment_company,
    )


def update_expected(state: State, ticker: str, day: date | None, today: date) -> None:
    """Save the estimates while the report is still to come, and follow a date that moves."""
    if day is None or day < today:
        return
    done = _iso_day(state.reported.get(ticker))
    if done and (day - done).days < SAME_REPORT_DAYS:
        return  # Yahoo still shows the report that was handled
    saved = state.expected.get(ticker)
    saved_day = _iso_day(saved.day) if saved else None
    if saved_day == day == today:
        return  # today's estimates may already be the next quarter's
    if saved_day and saved_day <= today and (day - saved_day).days >= SAME_REPORT_DAYS:
        return  # the saved report is out, and this is the one after it
    state.expected[ticker] = fetch_expected(ticker, day)


def find_results(entries: list[Entry], state: State, today: date) -> list[Results]:
    """The reports to email now. Updates ``state`` as if the email has been sent."""
    found = []
    answered = 0
    for entry in entries:
        ticker = entry.ticker
        day = report_day(ticker)
        answered += day is not None
        update_expected(state, ticker, day, today)
        expected = state.expected.get(ticker)
        if expected is None or date.fromisoformat(expected.day) > today:
            continue
        results = collect(entry, expected, today)
        if results is None and (today - date.fromisoformat(expected.day)).days < GIVE_UP_DAYS:
            log.info("%s: reported %s, no numbers yet", ticker, expected.day)
            continue
        if results is None:
            log.warning("%s: no numbers %d days after the report date; left to the weekly report", ticker, GIVE_UP_DAYS)
        else:
            found.append(results)
        state.reported[ticker] = expected.day
        del state.expected[ticker]
    if entries and not answered and not found:
        raise ResultsError("no report dates: Yahoo did not answer")
    listed = {entry.ticker for entry in entries}
    state.expected = {ticker: expected for ticker, expected in state.expected.items() if ticker in listed}
    return found


def build_results_email(
    results: list[Results], settings: EmailSettings, today: date, web_url: str | None = None
) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = headline(results)
    message["From"] = settings.user
    message["To"] = ", ".join(settings.recipients)
    message.set_content(render_results_text(results, today, web_url))
    message.add_alternative(render_results_html(results, today, web_url), subtype="html")
    return message


def _write(message: EmailMessage) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUTPUT_DIR / "results_day.eml"
    target.write_bytes(bytes(message))
    print(target)


def run(
    today: date,
    settings: EmailSettings,
    dry_run: bool = False,
    web_url: str | None = None,
    send: Callable[[EmailMessage, EmailSettings], None] = send_email,
) -> int:
    """Check, email and remember; returns how many reports were emailed.

    The state is stored only after the email went out, so a failed send is
    tried again on the next run.
    """
    entries = load_watchlist()
    if not entries:
        raise ResultsError("the watchlist is empty")
    path = results_state_path()
    state = load_state(path)
    with yahoo.run_cache():
        results = find_results(entries, state, today)
    if results:
        message = build_results_email(results, settings, today, web_url)
        if dry_run:
            _write(message)
        else:
            send(message, settings)
    if not dry_run:
        save_state(path, state)
    return len(results)


def preview(ticker: str, day: date, settings: EmailSettings, web_url: str | None = None) -> int:
    """Write the email for a report that is already out, without expected sales: Yahoo no longer has them."""
    name = next((entry.name for entry in load_watchlist() if entry.ticker == ticker), None)
    with yahoo.run_cache():
        results = collect(Entry(ticker, name), Expected(day=day.isoformat()), date.today())
    if results is None:
        raise ResultsError(f"no numbers for {ticker} on {day}")
    _write(build_results_email([results], settings, day, web_url))
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m weekly_close.results_day", description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="write the email to output/ instead of sending it")
    parser.add_argument(
        "--preview", nargs=2, metavar=("TICKER", "DAY"), help="write the email for an earlier report, e.g. SECU-B.ST 2026-10-23"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    use_system_certificates()
    try:
        settings, web_url = settings_from_env(), web_url_from_env()
        if settings is None:
            if not args.dry_run and not args.preview:
                raise EmailConfigError("Email is not configured; see docs/results-day.md.")
            settings = EmailSettings(user="you@example.com", password="", recipients=("you@example.com",))
        if args.preview:
            day = _iso_day(args.preview[1])
            if day is None:
                parser.error("DAY must be a date such as 2026-10-23")
            count = preview(args.preview[0].upper(), day, settings, web_url)
        else:
            count = run(date.today(), settings, dry_run=args.dry_run, web_url=web_url)
    except EmailSendError as exc:
        print(f"Sending the results email failed: {exc}", file=sys.stderr)
        return 1
    except (ResultsError, EmailConfigError) as exc:
        print(f"Results day: {exc}", file=sys.stderr)
        return 1
    print(f"Results from {count} stock(s)." if count else "Nothing to report today.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
