"""Collects a week's data into a `WeeklyReport`, then saves it as JSON, Markdown and HTML.

Fetching and computing live here; wording and layout live in the templates
(``render.py``). Each stock is collected in isolation and four at a time, so
one failing stock or source never costs the whole report.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, UTC
from pathlib import Path
from collections.abc import Callable, Iterable

from weekly_close.deadline import call_with_deadline, map_with_deadline
from weekly_close.company_data import (
    fetch_analyst_recommendations,
    fetch_basic_ownership_info,
    fetch_company_snapshot,
    fetch_earnings_calendar,
    fetch_insider_transactions,
    fetch_ticker_news,
)
from weekly_close.fi_registers import Registers, load_registers, save_registers_state
from weekly_close.dividends import fetch_dividends
from weekly_close.beta import fetch_beta
from weekly_close.estimates import fetch_estimates
from weekly_close.first_look import fetch_first_look
from weekly_close.fundamentals import MOMENTUM_HISTORY_DAYS, fetch_fundamentals, fetch_momentum
from weekly_close.history import announced_reports, apply_history, load_weeks, previous_week, stocks_seen_before
from weekly_close.llm.client import LLMUnavailableError, explain_error, generate_ai_outlook
from weekly_close.market_data import (
    INDEX_SYMBOLS,
    fetch_index_data,
    fetch_stock_data,
    fetch_stock_metrics,
    six_month_closes,
    summarize_performance,
)
from weekly_close import run_summary, yahoo
from weekly_close.peers import fetch_peers
from weekly_close.rates import fetch_rates
from weekly_close.results import add_own_eps, fetch_next_report, latest_results
from weekly_close.news.cision import company_search_name, fetch_company_press_releases
from weekly_close.news.company_pages import fetch_company_page_releases
from weekly_close.news.yahoo_press import fetch_yahoo_press_releases
from weekly_close.llm.cache import CACHE_PATH as LLM_CACHE_PATH
from weekly_close.paths import GRAPHS_DIR, OUTPUT_DIR
from weekly_close.report.formatting import (  # noqa: F401  (re-exported for callers and tests)
    format_compact,
    format_currency,
    format_fraction,
    format_number,
    format_ratio,
    heading_anchor,
)
from weekly_close.report.model import (
    AnalystRatings,
    ComingReport,
    Company,
    Event,
    IndexSnapshot,
    InsiderBuying,
    UsCfoList,
    InsiderTrade,
    Metrics,
    NewsItem,
    Outlook,
    OverviewRow,
    Ownership,
    Performance,
    PressRelease,
    ShortInterest,
    StockSnapshot,
    TipsResult,
    WeeklyReport,
    YearReview,
    WorldMarkets,
)
from weekly_close.report.insiders import insider_buying
from weekly_close.report.render import render_html, render_markdown, render_stock_markdown, report_audience
from weekly_close.report.year import this_year_change, year_review, year_to_review
from weekly_close.report.summary import Move, cluster_buy_line, week_summary_lines
from weekly_close.report.context import price_context_lines
from weekly_close.report.risk import annualized_volatility, max_drawdown
from weekly_close.report.clean import clean
from weekly_close.report.dividends import table_yield
from weekly_close.report.results import weekly_text
from weekly_close.report.scorecard import apply_scorecards, apply_signals
from weekly_close.report.splits import split_from
from weekly_close.report.tips import apply_tips, change_since, score_tips
from weekly_close.report.upcoming import DEFAULT_DAYS as COMING_UP_DAYS, upcoming_events
from weekly_close.sectors import classify as classify_sector, extract_lens
from weekly_close.seen_news import SeenNews, load_seen, save_seen
from weekly_close.storage import save_report, save_report_file
from weekly_close import us_cfo
from weekly_close.thesis import check as check_thesis
from weekly_close.watchlist import load_watchlist
from weekly_close.world import fetch_world_markets

log = logging.getLogger(__name__)


def _has_value(value) -> bool:
    """False for empty values and the "N/A" placeholder company_data uses."""
    return value not in (None, "", "N/A")


def _short_summary(text: str | None, max_chars: int = 240) -> str | None:
    """First sentence of a company description, capped in length."""
    if not text:
        return None
    # A lower-case word after the full stop is the same sentence: "Apple Inc. designs ...".
    first = re.split(r"(?<=[a-z0-9)%][.!?])\s+(?=[A-Z])", text.strip(), maxsplit=1)[0]
    return first if len(first) <= max_chars else first[: max_chars - 3].rsplit(" ", 1)[0].rstrip(",") + "..."


def analyst_ratings(records: list[dict]) -> AnalystRatings | None:
    """yfinance's buy/hold/sell counts for the latest period, if any."""
    for record in records or []:
        if "strongBuy" not in record and "buy" not in record:
            continue
        if str(record.get("period", "0m")) != "0m":
            continue
        ratings = AnalystRatings(
            buy=int(record.get("strongBuy") or 0) + int(record.get("buy") or 0),
            hold=int(record.get("hold") or 0),
            sell=int(record.get("sell") or 0) + int(record.get("strongSell") or 0),
        )
        return ratings if ratings.total else None
    return None


# Releases fetched per stock, and how they are shown: everything from the last
# PRESS_RELEASE_RECENT_DAYS days (at most PRESS_RELEASE_MAX_SHOWN), otherwise the
# latest one if it is less than PRESS_RELEASE_STALE_DAYS old.
PRESS_RELEASE_FETCH_LIMIT = 5
PRESS_RELEASE_MAX_SHOWN = 5
PRESS_RELEASE_RECENT_DAYS = 30
PRESS_RELEASE_STALE_DAYS = 180


def select_press_releases(releases: list[dict], now=None) -> tuple[list[PressRelease], str | None]:
    """The releases to show, newest first, and a note when only an older one is shown."""
    now = now or datetime.now(UTC)

    dated = []
    for release in releases:
        try:
            published = datetime.fromisoformat(release.get("pubDate") or "")
        except ValueError:
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=UTC)
        dated.append((published, release))
    dated.sort(key=lambda pair: pair[0], reverse=True)

    recent = [pair for pair in dated if now - pair[0] <= timedelta(days=PRESS_RELEASE_RECENT_DAYS)]
    if recent:
        shown, note = recent[:PRESS_RELEASE_MAX_SHOWN], None
    elif dated and now - dated[0][0] <= timedelta(days=PRESS_RELEASE_STALE_DAYS):
        shown, note = dated[:1], f"Nothing in the last {PRESS_RELEASE_RECENT_DAYS} days."
    else:
        return [], None

    return [
        PressRelease(
            day=published.date().isoformat(),
            title=release.get("title") or "(no title)",
            link=release.get("link") or None,
            financial_report=release.get("type") == "FinancialReport",
        )
        for published, release in shown
    ], note


def mark_new_releases(
    ticker: str, releases: list[PressRelease], note: str | None, seen: SeenNews | None = None
) -> None:
    """Mark the releases no earlier report showed, and remember them all.

    With a ``note`` the one release shown is an old one, there so the section
    isn't empty: it is remembered but never marked as new.
    """
    if seen is None:
        return
    items = [{"title": release.title, "link": release.link, "day": release.day} for release in releases]
    for release, item in zip(releases, items, strict=True):
        release.is_new = note is None and seen.is_new_release(ticker, item)
    seen.remember_releases(ticker, items, date.today())


INDEX_LABELS = {"swedish": "Sweden", "us": "United States"}
INDEX_SYMBOL_NAMES = {
    "^OMX": "OMXS30",
    "^OMXS30": "OMXS30",
    "^OMXSPI": "OMXSPI",
    "^GSPC": "S&P 500",
}


def _pick_value(record: dict, *keys: str):
    if not record:
        return None
    for key in keys:
        if record.get(key) is not None:
            return record.get(key)
    lowered = {str(k).lower(): v for k, v in record.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if value is not None:
            return value
    return None


def _select_best_index_history(name: str, symbol: str):
    symbols_to_try = [symbol]
    if name == "swedish":
        symbols_to_try = ["^OMX", "^OMXSPI", "^OMXS30"]

    best_history = None
    best_symbol = None
    best_score = 0
    for s in symbols_to_try:
        history = fetch_index_data(s, 180)
        if history is None or history.empty or "Close" not in history.columns:
            continue
        score = len(history["Close"].dropna())
        if score > best_score:
            best_history = history
            best_symbol = s
            best_score = score

    return best_symbol, best_history


def _earnings_lines(item: dict, today: str | None = None) -> list[str]:
    """Readable lines for one earnings-calendar record from yfinance."""
    today = today or date.today().isoformat()
    lines = []
    event = _pick_value(item, "Earnings Date", "earningsDate", "Date", "date")
    if event:
        line = f"Next report: {event}"
        average = _pick_value(item, "Earnings Average")
        low = _pick_value(item, "Earnings Low")
        high = _pick_value(item, "Earnings High")
        if average is not None:
            line += f" (EPS estimate {format_ratio(average)}"
            if low is not None and high is not None:
                line += f", range {format_ratio(low)}–{format_ratio(high)}"
            line += ")"
        lines.append(line)
    ex_dividend = _pick_value(item, "Ex-Dividend Date")
    # yfinance also returns the last, already passed ex-dividend date.
    if ex_dividend and str(ex_dividend) >= today:
        lines.append(f"Ex-dividend date: {ex_dividend}")
    return lines


def collect_coming_up(tickers: Iterable[str], today=None) -> list[Event]:
    """Results and ex-dividend days in the next two weeks; a ticker without data is skipped."""
    records = {}
    for ticker in tickers:
        try:
            records[ticker] = fetch_earnings_calendar(ticker, max_items=3)
        except Exception:
            continue
    return [
        Event(day=day.isoformat(), ticker=ticker, what=what)
        for day, ticker, what in upcoming_events(records, today or date.today())
    ]


def collect_indexes() -> list[IndexSnapshot]:
    indexes = []
    for name, symbol in INDEX_SYMBOLS.items():
        best_symbol, best_history = _select_best_index_history(name, symbol)
        label = INDEX_LABELS.get(name, name.title())
        if best_history is None:
            indexes.append(IndexSnapshot(label=label, name=INDEX_SYMBOL_NAMES.get(symbol, symbol)))
            continue
        performance = summarize_performance(best_history)
        indexes.append(
            IndexSnapshot(
                label=label,
                name=INDEX_SYMBOL_NAMES.get(best_symbol, best_symbol),
                symbol=best_symbol,
                performance=Performance(**performance, this_year=_this_year(best_symbol)),
                chart=plot_recent_history(best_history, best_symbol),
            )
        )
    return indexes


def _this_year(symbol: str) -> float | None:
    try:
        return this_year_change(fetch_stock_data(symbol, YEAR_HISTORY_DAYS), date.today())
    except Exception as exc:  # A line less, not a section less.
        log.warning("no change this year for %s: %r", symbol, exc)
        return None


def collect_week_summary(tickers: Iterable[str]) -> list[str]:
    """"The week in two minutes" sentences; empty if the data can't be fetched."""
    try:
        indexes = []
        benchmark = None
        for name, symbol in INDEX_SYMBOLS.items():
            try:
                best_symbol, history = _select_best_index_history(name, symbol)
                performance = summarize_performance(history)
            except Exception as exc:
                log.warning("week summary: no usable data for %s: %r", symbol, exc)
                continue
            if history is None:
                continue
            label = INDEX_SYMBOL_NAMES.get(best_symbol, best_symbol)
            indexes.append(Move(label, performance.get("one_week"), performance.get("six_months")))
            if name == "swedish":
                benchmark = label

        stocks = []
        for ticker in tickers:
            try:
                performance = summarize_performance(fetch_stock_data(ticker, 180))
            except Exception as exc:  # One stock's odd data must not cost the whole summary.
                log.warning("week summary: no usable prices for %s: %r", ticker, exc)
                performance = {}
            stocks.append(Move(ticker, performance.get("one_week"), performance.get("six_months")))
        return week_summary_lines(indexes, stocks, benchmark)
    except Exception as exc:  # The summary is a bonus; never lose the report over it.
        log.warning("could not build the week summary: %r", exc)
        run_summary.section_failed("week summary")
        return []


# Trading days of prices that hold a whole calendar year and the close before it; the same as momentum asks
# for, so nothing extra is fetched.
YEAR_HISTORY_DAYS = MOMENTUM_HISTORY_DAYS


def collect_year_review(tickers: Iterable[str], today: date) -> YearReview | None:
    """The year that just ended, in the first report of a new one; None in every other report."""
    year = year_to_review(today)
    if year is None:
        return None
    histories = {ticker: fetch_stock_data(ticker, YEAR_HISTORY_DAYS) for ticker in tickers}
    currencies = {ticker: fetch_stock_metrics(ticker).get("currency") for ticker in histories}
    symbol, history = _select_best_index_history("swedish", INDEX_SYMBOLS["swedish"])
    index = fetch_stock_data(symbol, YEAR_HISTORY_DAYS) if history is not None else None
    return year_review(year, histories, currencies, INDEX_SYMBOL_NAMES.get(symbol, symbol), index)


def last_trading_day(day: date) -> date:
    """The weekday on or before ``day``: Friday for a weekend report. Exchange holidays are not known here."""
    while day.weekday() >= 5:  # Saturday or Sunday
        day -= timedelta(days=1)
    return day


def latest_price_day(tickers: Iterable[str], today: date) -> date:
    """The day of the newest close among the stocks, so a week that ends with a holiday isn't dated on it."""
    latest = last_trading_day(today)
    days = []
    for ticker in tickers:
        history = fetch_stock_data(ticker, 180)
        closes = () if history is None else history["Close"].dropna()
        if len(closes):
            days.append(closes.index[-1].date())
    return min(max(days), latest) if days else latest


# Gains blue, losses orange: unlike green/red, readable with red-green colour
# blindness, and the same colours as the HTML report.
UP_COLOR = "#1F5FA8"
DOWN_COLOR = "#B4530A"


def chart_color(first: float, last: float) -> str:
    return UP_COLOR if last >= first else DOWN_COLOR


def chart_title(ticker: str, first: float, last: float, days: int) -> str:
    """E.g. "SWEC-B.ST · +4.1% over the last 30 trading days"."""
    if first:
        return f"{ticker} · {(last / first - 1) * 100:+.1f}% over the last {days} trading days"
    return f"{ticker} · last {days} trading days"


# Stock sections are built in parallel. Charts use matplotlib's object API
# (no pyplot global state), and the lock keeps font and file handling serial.
_plot_lock = threading.Lock()


def plot_recent_history(history, ticker: str, days: int = 30) -> str | None:
    try:
        from matplotlib.figure import Figure
    except ImportError:
        return None

    close_series = history["Close"].dropna()
    if close_series.empty:
        return None

    subset = close_series.tail(days)
    if subset.empty:
        return None

    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    safe_ticker = re.sub(r"[^A-Za-z0-9_.-]+", "_", ticker)
    image_name = f"{safe_ticker}_last_{len(subset)}d.png"
    image_path = GRAPHS_DIR / image_name

    # Compact chart, coloured by direction over the period.
    first, last = float(subset.iloc[0]), float(subset.iloc[-1])
    color = chart_color(first, last)
    with _plot_lock:
        _draw_chart(Figure(figsize=(6, 2.2)), subset, ticker, first, last, color, image_path)

    # Relative to the report file, which is written to OUTPUT_DIR.
    return (Path(GRAPHS_DIR.name) / image_name).as_posix()


def _draw_chart(fig, subset, ticker: str, first: float, last: float, color: str, image_path: Path) -> None:
    ax = fig.subplots()
    ax.plot(subset.index, subset.values, color=color, linewidth=1.8)
    ax.fill_between(subset.index, subset.values, subset.min(), color=color, alpha=0.08)
    # Mark the latest close so the eye finds "now" at once.
    ax.plot(subset.index[-1], last, marker="o", markersize=4, color=color)
    ax.set_title(chart_title(ticker, first, last, len(subset)), fontsize=9, loc="left")
    ax.tick_params(labelsize=7)
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(image_path, dpi=150)


def _metrics(metrics: dict, history) -> Metrics:
    """``metrics`` holds Yahoo's figures and the fundamentals; risk comes from ``history``."""
    known = {name: metrics.get(name) for name in Metrics.__dataclass_fields__ if name in metrics}
    return Metrics(**known, volatility=annualized_volatility(history), max_drawdown=max_drawdown(history))


def news_items(ticker: str, news: list[dict], seen: SeenNews | None = None) -> list[NewsItem]:
    """News items no earlier report showed come first, marked new.

    The items are remembered in ``seen`` so the next report can tell them apart.
    """
    new, earlier = seen.split(ticker, news) if seen is not None else ([], list(news))
    items = [
        NewsItem(
            title=item.get("title") or "(no title)",
            publisher=item.get("publisher", "unknown"),
            link=item.get("link") or "",
            is_new=is_new,
        )
        for item, is_new in [(n, True) for n in new] + [(n, False) for n in earlier]
    ]
    if seen is not None:
        seen.remember(ticker, news, date.today())
    return items


def _company(snapshot: dict) -> Company:
    facts = [snapshot.get(key) for key in ("sector", "industry", "country", "website")]
    business_summary = snapshot.get("long_business_summary")
    return Company(
        facts=[str(fact) for fact in facts if _has_value(fact)],
        summary=_short_summary(business_summary) if _has_value(business_summary) else None,
    )


def _ownership(ownership: dict) -> Ownership | None:
    inst = ownership.get("institutional_percent")
    ins = ownership.get("insider_percent")
    major = ownership.get("major_holders")
    if major in ("", [], "N/A"):
        major = None
    if inst is None and ins is None and major is None:
        return None
    return Ownership(institutions=inst, insiders=ins, major_holders=None if major is None else str(major))


def _insider_trades(records: list[dict]) -> list[InsiderTrade]:
    return [
        InsiderTrade(
            owner=str(_pick_value(tx, "Insider", "insider", "Name", "name") or "unknown"),
            transaction=str(
                _pick_value(tx, "Transaction", "transaction", "TransactionType", "transactionType") or "unknown"
            ),
            shares=str(_pick_value(tx, "Shares", "shares", "SharesTraded", "sharesTraded") or "N/A"),
            value=str(_pick_value(tx, "Value", "value", "Cost", "cost") or "N/A"),
        )
        for tx in records
    ]


def _insider_buying(summary, history, metrics: dict, today: date) -> InsiderBuying | None:
    """The stock's insider purchases, set against its price."""
    closes = history["Close"].dropna()
    return insider_buying(
        summary,
        today,
        price=float(closes.iloc[-1]),
        high=metrics.get("fifty_two_week_high"),
        closes={day.date().isoformat(): float(close) for day, close in closes.items()},
    )


def _short_interest(summary) -> ShortInterest | None:
    if summary is None:
        return None
    return ShortInterest(percent=summary.percent, as_of=summary.as_of, change=summary.change)


def _expect[T](value: T, like: T) -> T:
    """``value`` if it is the same kind of thing as ``like`` (anything goes when that is None)."""
    if like is not None and not isinstance(value, type(like)):
        raise TypeError(f"expected {type(like).__name__}, got {type(value).__name__}")
    return value


def _part[T](ticker: str, part: str, fn: Callable[[], T], fallback: T) -> T:
    """``fn()``, or ``fallback`` when it fails: one odd answer costs its part, not the whole stock.

    An answer of another kind than ``fallback`` (text instead of a dict, say) counts as a failure.
    """
    try:
        return _expect(fn(), fallback)
    except Exception as exc:
        log.warning("%s: %s left out: %r", ticker, part, exc)
        run_summary.part_failed(ticker, part)
        return fallback


def collect_stock(
    ticker: str,
    include_outlook: bool = False,
    seen: SeenNews | None = None,
    registers: Registers | None = None,
    chosen_peers: Iterable[str] = (),
    announced: ComingReport | None = None,
    is_new: bool = False,
) -> StockSnapshot:
    """Everything the report shows about one stock.

    Only the prices are required: any other part that fails is left out and
    noted. Raises when the prices themselves can't be used.

    ``registers`` holds this run's Finansinspektionen data (insider
    purchases, short interest); without it those sections are left out.
    ``chosen_peers`` are the similar companies named in the watchlist, and
    ``announced`` the report that was still to come last week. A stock that
    ``is_new`` on the watchlist also gets a first look at its last years.
    """
    history = fetch_stock_data(ticker, 180)
    if history is None:
        run_summary.no_prices(ticker)
        return StockSnapshot(ticker=ticker, error="no_prices")

    def part[T](name: str, fn: Callable[[], T], fallback: T) -> T:
        return _part(ticker, name, fn, fallback)

    # Fundamentals and momentum join Yahoo's metrics, so the AI outlook sees them too.
    metrics = {
        **part("metrics", lambda: fetch_stock_metrics(ticker), {}),
        **part("fundamentals", lambda: fetch_fundamentals(ticker), {}),
        "momentum_12_1": part("momentum", lambda: fetch_momentum(ticker), None),
        "beta": part("beta", lambda: fetch_beta(ticker), None),
    }
    performance = summarize_performance(history)
    stock = StockSnapshot(
        ticker=ticker,
        currency=metrics.get("currency"),
        last_close=float(history["Close"].dropna().iloc[-1]),
        performance=Performance(**performance, this_year=_this_year(ticker)),
        context=part("price context", lambda: price_context_lines(history, metrics), []),
        chart=part("price chart", lambda: plot_recent_history(history, ticker), None),
        metrics=part("metrics table", lambda: _metrics(metrics, history), Metrics()),
    )

    stock.split = part("share split", lambda: split_from(history, date.today()), None)
    news = part("news", lambda: fetch_ticker_news(ticker, max_items=3), [])
    stock.news = part("news", lambda: news_items(ticker, news, seen), [])

    snapshot = part("company profile", lambda: fetch_company_snapshot(ticker), {})
    # The company's own press releases, found on Cision by company name (Yahoo's
    # news feed is often empty). Full text is only needed for the AI outlook.
    search_name = part("company name", lambda: company_search_name(snapshot.get("name")), None)
    press_releases = (
        part(
            "press releases",
            lambda: fetch_company_press_releases(
                search_name, ticker=ticker, max_items=PRESS_RELEASE_FETCH_LIMIT, fetch_content=include_outlook
            ),
            [],
        )
        if search_name
        else []
    )

    def none_recent() -> bool:
        return not part("press releases", lambda: select_press_releases(press_releases)[0], [])

    if none_recent():
        # Not on Cision, or no longer (its search still finds releases from
        # years ago): a few companies are read from their own pages.
        press_releases = part(
            "press releases",
            lambda: fetch_company_page_releases(
                ticker, max_items=PRESS_RELEASE_FETCH_LIMIT, fetch_content=include_outlook
            ),
            [],
        )
    if search_name and none_recent():
        # Yahoo has what the company sent through a newswire.
        press_releases = part(
            "press releases",
            lambda: fetch_yahoo_press_releases(search_name, ticker, max_items=PRESS_RELEASE_FETCH_LIMIT),
            [],
        )
    stock.press_releases, stock.press_note = part(
        "press releases", lambda: select_press_releases(press_releases), ([], None)
    )
    part("press releases", lambda: mark_new_releases(ticker, stock.press_releases, stock.press_note, seen), None)
    stock.company = part("company profile", lambda: _company(snapshot), Company())
    stock.name = search_name
    if registers is not None:
        stock.insider_buying = part(
            "insider purchases",
            lambda: _insider_buying(registers.insiders(snapshot.get("name")), history, metrics, registers.today),
            None,
        )
        stock.short_interest = part(
            "short interest", lambda: _short_interest(registers.short_interest(ticker, snapshot.get("name"))), None
        )

    ownership = part("ownership", lambda: fetch_basic_ownership_info(ticker), {})
    stock.ownership = part("ownership", lambda: _ownership(ownership), None)
    stock.insider_trades = part(
        "insider activity", lambda: _insider_trades(fetch_insider_transactions(ticker, max_items=3)), []
    )
    # yfinance returns buy/hold/sell counts per period, not per-firm notes.
    stock.analysts = part(
        "analyst ratings", lambda: analyst_ratings(fetch_analyst_recommendations(ticker, max_items=3)), None
    )
    stock.earnings = part(
        "earnings calendar",
        lambda: [line for item in fetch_earnings_calendar(ticker, max_items=3) for line in _earnings_lines(item)],
        [],
    )
    stock.coming_report = part("next report", lambda: fetch_next_report(ticker, date.today()), None)
    stock.results = part("results", lambda: _results(stock, announced, history), None)
    stock.estimates = part("estimates", lambda: fetch_estimates(ticker), None)
    if stock.estimates is not None:
        part("company's own EPS", lambda: add_own_eps(ticker, stock.estimates.surprise), None)
    stock.dividends = part("dividends", lambda: fetch_dividends(ticker), None)
    if (paid := part("dividend yield", lambda: table_yield(stock), None)) is not None:
        stock.metrics.dividend_yield = paid  # one yield everywhere, from what was really paid
    if is_new:
        stock.first_look = part("first look", lambda: fetch_first_look(ticker), None)
    kind = part(
        "sector", lambda: classify_sector(ticker, snapshot.get("sector"), snapshot.get("industry")), None
    )
    stock.peers = part("similar companies", lambda: fetch_peers(ticker, chosen_peers, kind), None)

    if include_outlook:
        stock.sector_lens = part(
            "sector lens", lambda: _sector_lens(ticker, snapshot, press_releases, stock.last_close), None
        )
        stock.outlook_requested = True
        stock.outlook = part(
            "AI outlook", lambda: _outlook(ticker, metrics, performance, news, ownership, press_releases, search_name), None
        )
    return stock


def _results(stock: StockSnapshot, announced: ComingReport | None, history) -> str | None:
    """The past week's quarterly report in sentences."""
    results = latest_results(
        stock.ticker, stock.name or stock.ticker, announced, stock.coming_report, stock.press_releases,
        history["Close"], date.today(),
    )
    return weekly_text(results) if results else None


def _sector_lens(ticker, snapshot, press_releases, price):
    """Sector numbers from the newest financial report's text; None for other sectors or without it."""
    kind = classify_sector(ticker, snapshot.get("sector"), snapshot.get("industry"))
    if kind is None:
        return None
    report = next(
        (pr for pr in press_releases if pr.get("type") == "FinancialReport" and pr.get("content")), None
    )
    if report is None:
        return None
    return extract_lens(
        kind,
        snapshot.get("name") or ticker,
        report.get("title") or "financial report",
        (report.get("pubDate") or "")[:10],
        report["content"],
        price,
        cache_path=LLM_CACHE_PATH,
    )


def _outlook(ticker, metrics, performance, news, ownership, press_releases, name=None) -> Outlook | None:
    """The AI outlook, or None when the model is unavailable."""
    # Press release headlines and text give the LLM the company's own news. Cision's
    # search can return releases from years ago, which would read as current.
    oldest = (date.today() - timedelta(days=PRESS_RELEASE_STALE_DAYS)).isoformat()
    press_releases = [pr for pr in press_releases if (pr.get("pubDate") or "")[:10] >= oldest]
    press_texts = [pr["content"] for pr in press_releases if pr.get("content")]
    llm_news = list(news) + [
        {"title": pr.get("title"), "publisher": "company press release", "published": pr.get("pubDate")}
        for pr in press_releases
    ]
    try:
        fields = generate_ai_outlook(
            ticker,
            metrics,
            performance,
            llm_news,
            ownership,
            prior_texts=press_texts,
            cache_path=LLM_CACHE_PATH,
            company=name,
            today=date.today(),
        )
    except LLMUnavailableError as exc:
        log.warning("%s: AI outlook unavailable. %s", ticker, explain_error(exc))
        run_summary.outlook("unavailable")
        return None
    return Outlook(
        summary=fields.get("Summary", ""),
        strengths=fields.get("Strengths", ""),
        risks=fields.get("Risks", ""),
        outlook=fields.get("Outlook", ""),
    )


def build_markdown_section(ticker: str, include_outlook: bool = False, seen: SeenNews | None = None) -> str:
    """One stock's Markdown section (collect, then render)."""
    return render_stock_markdown(collect_stock(ticker, include_outlook=include_outlook, seen=seen))


def _collect_stock_safely(
    ticker: str,
    include_outlook: bool,
    seen: SeenNews | None = None,
    registers: Registers | None = None,
    chosen_peers: Iterable[str] = (),
    announced: ComingReport | None = None,
    is_new: bool = False,
) -> StockSnapshot:
    """Collect one stock; an unexpected error affects only that stock.

    Data sources (yfinance, Cision, the LLM) fail in many small ways. One bad
    ticker or a changed response shape should not cost the whole report.
    """
    started = time.monotonic()
    try:
        stock = collect_stock(
            ticker, include_outlook=include_outlook, seen=seen, registers=registers, chosen_peers=chosen_peers,
            announced=announced, is_new=is_new,
        )
        run_summary.stock_done(ticker, ok=True)
        log.info("%s done in %.0f s", ticker, time.monotonic() - started)
        return stock
    except Exception as exc:
        log.warning("%s section failed: %r", ticker, exc)
        run_summary.stock_done(ticker, ok=False)
        return StockSnapshot(ticker=ticker, error=type(exc).__name__)


# Stocks fetched at the same time. Each makes about ten network calls; a few
# in parallel cut the run time without looking like a burst to Yahoo.
STOCK_WORKERS = 4

# Time limits in seconds. Every request already has its own timeout; these cap
# the sum, so a source that answers slowly over and over can't stall the run.
# A stock gets room for two LLM calls (outlook and sector lens) with a retry.
PREFETCH_SECONDS_PER_STOCK = 90
STOCK_SECONDS = 300
STAGE_SECONDS = 180
US_CFO_SECONDS = us_cfo.WAIT_SECONDS + 120  # the filings, then a price for each company


def _stage(label: str, fn, fallback, timeout: float | None = None):
    """Run one overview stage with a progress line and a time limit.

    A stage that runs out of time is counted as failed in the run summary and
    gives ``fallback()``; the report goes on without it. So does one that raises.
    """
    log.info("%s...", label)

    def timed_out():
        run_summary.section_failed(label)
        return fallback()

    try:
        return call_with_deadline(fn, timeout=timeout or STAGE_SECONDS, on_timeout=timed_out, name=label)
    except Exception as exc:
        log.warning("%s failed: %r", label, exc)
        run_summary.section_failed(label)
        return fallback()


def _step(label: str, fn: Callable[[], object]) -> None:
    """Run one step over data already collected; a failure leaves out what it adds and nothing else."""
    try:
        fn()
    except Exception as exc:
        log.warning("%s failed: %r", label, exc)
        run_summary.section_failed(label)


def _stock_timed_out(ticker: str) -> StockSnapshot:
    run_summary.stock_done(ticker, ok=False)
    return StockSnapshot(ticker=ticker, error="TimeoutError")


def prefetch_prices(tickers: Iterable[str]) -> None:
    """Fetch every stock's price history and ``.info`` in parallel, up front.

    The summary, "Coming up" and watchlist table read them one stock at a
    time; with the caches warm those reads are instant. Never raises.
    """

    def fetch(ticker: str) -> None:
        try:
            fetch_stock_data(ticker, 180)
            fetch_stock_metrics(ticker)
        except Exception:
            pass

    map_with_deadline(
        fetch, tickers, workers=STOCK_WORKERS, timeout=PREFETCH_SECONDS_PER_STOCK, on_timeout=lambda ticker: None
    )


def generate_weekly_report(
    connection, tickers: Iterable[str], include_outlook: bool = True, audience: str | None = None
) -> str:
    """Collect, render and save the report; returns the Markdown file's path.

    The same report is written as ``.json`` (the data), ``.md`` and ``.html``.
    ``audience="beginner"`` (or ``WEEKLY_CLOSE_AUDIENCE=beginner``) renders the
    Markdown and HTML with plain-language notes; the data is the same.
    """
    audience = report_audience(audience)
    tickers = list(tickers)
    with yahoo.run_cache(), run_summary.tracking():
        log.info("Generating the report for %d stock(s)", len(tickers))
        report = collect_report(tickers, include_outlook)
        for stock in report.stocks:
            # SQLite connections belong to one thread, so sections are saved here.
            _step(
                f"Saving {stock.ticker}'s section",
                lambda stock=stock: save_report(connection, stock.ticker, render_stock_markdown(stock)),
            )
        return save_report_files(connection, report, audience)


def new_report(generated: datetime) -> WeeklyReport:
    """An empty report for a run at ``generated``: the ISO week and the price date."""
    week_year, week, _ = generated.date().isocalendar()
    return WeeklyReport(
        generated=generated.strftime("%Y-%m-%d %H:%M:%S"),
        week=week,
        week_year=week_year,
        prices_as_of=last_trading_day(generated.date()).isoformat(),
        coming_up_days=COMING_UP_DAYS,
    )


def collect_report(tickers: list[str], include_outlook: bool = True) -> WeeklyReport:
    """Everything the report shows, as data. Never raises for a failing source."""
    log.info("Prices for %d stock(s)...", len(tickers))
    filings = us_cfo.start(date.today())  # takes minutes, so it runs beside everything below
    prefetch_prices(tickers)
    generated = datetime.now()
    report = new_report(generated)
    report.prices_as_of = _stage(
        "Price date",
        lambda: latest_price_day(tickers, generated.date()).isoformat(),
        lambda: report.prices_as_of,
    )
    report.week_summary = _stage("The week in two minutes", lambda: collect_week_summary(tickers), list)
    report.year = _stage("The year", lambda: collect_year_review(tickers, generated.date()), lambda: None)
    report.world = _stage("World markets", fetch_world_markets, lambda: WorldMarkets(failed=True))
    rates_day = last_trading_day(generated.date())
    report.rates = _stage("Swedish rates", lambda: fetch_rates(rates_day), lambda: None)
    # The first chart also loads matplotlib, which can be slow just after an install.
    indexes = _stage("Stockholm indexes and charts", collect_indexes, lambda: None)
    report.indexes = indexes or []
    report.indexes_failed = indexes is None
    report.coming_up = _stage("Coming up", lambda: collect_coming_up(tickers), list)
    report.overview, report.overview_missing = _stage(
        "Watchlist table", lambda: collect_watchlist_overview(tickers), lambda: ([], list(tickers))
    )
    if not tickers:
        clean(report)
        return report

    today = date.today()
    seen = _stage("Seen news", lambda: _expect(load_seen(), SeenNews()), lambda: SeenNews(first_run=True))
    registers = _stage(
        "Finansinspektionen registers",
        lambda: _expect(collect_registers(), Registers(today=today)),
        lambda: Registers(today=today),
    )
    chosen = _chosen_peers()
    slug = f"{report.week_year:04d}-{report.week:02d}"
    announced = _stage("Last week's report dates", lambda: _expect(announced_reports(slug), {}), dict)
    # Not a set: no earlier week is stored, so no stock can be called new.
    known = _stage("New stocks", lambda: stocks_seen_before(slug), lambda: None)
    log.info("Stock sections (%d at a time)...", STOCK_WORKERS)
    report.stocks = map_with_deadline(
        lambda ticker: _collect_stock_safely(
            ticker, include_outlook=include_outlook, seen=seen, registers=registers, chosen_peers=chosen.get(ticker, ()),
            announced=announced.get(ticker), is_new=isinstance(known, set) and ticker not in known,
        ),
        tickers,
        workers=STOCK_WORKERS,
        timeout=STOCK_SECONDS,
        on_timeout=_stock_timed_out,
    )
    _save_seen_safely(seen)
    if filings is not None:
        report.us_cfo = _stage(
            "US finance chiefs", lambda: collect_us_cfo(filings), lambda: UsCfoList(failed=True), timeout=US_CFO_SECONDS
        )
    _step("Short interest state", lambda: save_registers_state(registers))
    # Everything below reads the collected data, so it is made safe to read first.
    clean(report)
    report.week_summary.extend(_cluster_lines(report.stocks))
    report.insiders_failed = registers.purchases is None
    _step("Scorecard", lambda: apply_scorecards(report.stocks, insiders_known=not report.insiders_failed))
    _step("Tips", lambda: apply_tips(report))
    report.tips_result = _stage("Last week's tips", lambda: collect_tips_result(slug, report.prices_as_of), lambda: None)
    for stock in report.stocks:
        _step(f"{stock.ticker} signals", lambda stock=stock: apply_signals([stock], report.prices_as_of))
    _step("Theses", lambda: apply_theses(report.stocks))
    report.week_summary.extend(thesis_lines(report.stocks))
    report.problems = run_summary.problems()
    return report


def collect_tips_result(slug: str, until: str) -> TipsResult | None:
    """How the previous edition's tips have done; its stocks are priced even if they have left the watchlist."""
    before = previous_week(slug, load_weeks())
    if before is None or not before.tips:
        return None
    changes = {ticker: change_since(fetch_stock_data(ticker, 180), before.prices_as_of) for ticker in before.stocks}
    symbol, index = _select_best_index_history("swedish", INDEX_SYMBOLS["swedish"])
    if INDEX_SYMBOL_NAMES.get(symbol) != "OMXS30":
        index = None  # another index took its place
    return score_tips(before, changes, until, change_since(index, before.prices_as_of))


def _chosen_peers() -> dict[str, tuple[str, ...]]:
    """The similar companies named in the watchlist file, by stock; an unreadable file names none."""
    try:
        return {entry.ticker: entry.peers for entry in load_watchlist()}
    except Exception as exc:
        log.warning("could not read similar companies from the watchlist: %r", exc)
        return {}


def thesis_lines(stocks: list[StockSnapshot]) -> list[str]:
    """The summary line naming stocks whose thesis rule is broken this week."""
    broken = [stock.ticker for stock in stocks if stock.has_prices and stock.thesis and stock.thesis.holds is False]
    if not broken:
        return []
    return [f"**Thesis check:** your rule does not hold this week for {', '.join(broken)}."]


def apply_theses(stocks: list[StockSnapshot]) -> None:
    """Check each stock's thesis from the watchlist file; a missing or unreadable file means none."""
    try:
        entries = {entry.ticker: entry for entry in load_watchlist()}
    except (OSError, ValueError) as exc:
        log.warning("could not read theses from the watchlist: %r", exc)
        return
    for stock in stocks:
        entry = entries.get(stock.ticker)
        if entry is not None:
            stock.thesis = check_thesis(stock, entry.thesis, entry.watch)
            if not stock.name and entry.name:
                stock.name = entry.name  # Yahoo has no name: use the one in the watchlist


def collect_registers() -> Registers:
    """This run's Finansinspektionen data; a failing register only drops its sections."""
    registers = load_registers(date.today())
    if registers.purchases is None:
        run_summary.section_failed("FI insider register")
    if registers.shorts is None:
        run_summary.section_failed("FI short register")
    return registers


def collect_us_cfo(filings: us_cfo.Reading) -> UsCfoList:
    """The week's American CFO purchases, once the filings are read."""
    found = filings.result()
    if found.failed:
        run_summary.section_failed("US finance chiefs")
    return found


def _cluster_lines(stocks: list[StockSnapshot]) -> list[str]:
    """The summary line naming stocks where several insiders bought."""
    clustered = [stock for stock in stocks if stock.insider_buying is not None and stock.insider_buying.new_cluster]
    if not clustered:
        return []
    clusters = [(stock.ticker, stock.insider_buying.people) for stock in clustered]
    return [cluster_buy_line(clusters, clustered[0].insider_buying.window_days)]


def _save_seen_safely(seen: SeenNews) -> None:
    """Store which news this report showed; a failure must not lose the report."""
    try:
        seen.prune(date.today())
        save_seen(seen)
    except Exception as exc:
        log.warning("could not save the seen-news state: %r", exc)


# Report files are output/weekly_close_<date>_<time>.{json,md,html}. Reports
# written before the rename are named daily_report_*.md; the CLI still finds those.
REPORT_FILE_PREFIX = "weekly_close_"
LEGACY_REPORT_FILE_PREFIX = "daily_report_"


def report_path_for(generated: str, suffix: str = ".md") -> Path:
    safe_name = generated.replace(":", "-").replace(" ", "_")
    return OUTPUT_DIR / f"{REPORT_FILE_PREFIX}{safe_name}{suffix}"


def save_report_files(connection, report: WeeklyReport, audience: str = "standard") -> str:
    """Store the week's numbers, then write the JSON data, the Markdown and the HTML.

    Returns the Markdown path. Storing the week first fills each stock's
    "What changed" lines from the newest earlier week.
    """
    apply_history(report)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    markdown_path = report_path_for(report.generated)
    report.save(markdown_path.with_suffix(".json"))
    text = render_markdown(report, audience)
    markdown_path.write_text(text, encoding="utf-8")
    try:
        markdown_path.with_suffix(".html").write_text(render_html(report, audience), encoding="utf-8")
    except Exception as exc:  # The HTML page is a convenience; the report is saved.
        log.warning("could not write the HTML page: %r", exc)
    save_report_file(
        connection,
        str(markdown_path.resolve()),
        text,
        description=f"Report generated {report.generated}",
    )
    return str(markdown_path.resolve())


def _iso_day(day) -> str:
    """A price history's index entry (a Timestamp) as an ISO date."""
    return day.date().isoformat() if hasattr(day, "date") else str(day)[:10]


def _overview_row(ticker: str) -> OverviewRow | None:
    """Last close and performance for one stock, or None without price data."""
    history = fetch_stock_data(ticker, 180)
    if history is None or history.empty or "Close" not in history.columns:
        return None
    closes = six_month_closes(history)
    if closes.empty:
        return None
    performance = summarize_performance(history)
    return OverviewRow(
        ticker=ticker,
        last=float(closes.iloc[-1]),
        currency=_part(ticker, "currency", lambda: fetch_stock_metrics(ticker).get("currency"), None),
        one_week=performance.get("one_week"),
        six_months=performance.get("six_months"),
        dates=[_iso_day(day) for day in closes.index],
        closes=[round(float(value), 4) for value in closes],
    )


def collect_watchlist_overview(tickers: Iterable[str]) -> tuple[list[OverviewRow], list[str]]:
    """Every stock's recent moves, best week first, and the stocks without price data.

    Never raises.
    """
    rows, missing = [], []
    for ticker in tickers:
        try:
            row = _overview_row(ticker)
        except Exception:
            row = None
        if row is None:
            missing.append(ticker)
        else:
            rows.append(row)

    def week_key(row: OverviewRow) -> float:
        return float(row.one_week) if row.one_week is not None else float("-inf")

    rows.sort(key=week_key, reverse=True)
    return rows, missing
