"""Builds the Markdown report: index summary, one section per stock, charts."""
from __future__ import annotations
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

from weekly_close.company_data import (
    fetch_analyst_recommendations,
    fetch_basic_ownership_info,
    fetch_company_snapshot,
    fetch_earnings_calendar,
    fetch_insider_transactions,
    fetch_ticker_news,
)
from weekly_close.llm.client import LLMUnavailableError, generate_ai_forecast
from weekly_close.market_data import (
    INDEX_SYMBOLS,
    fetch_index_data,
    fetch_stock_data,
    fetch_stock_metrics,
    summarize_performance,
)
from weekly_close import yahoo
from weekly_close.news.cision import company_search_name, fetch_company_press_releases
from weekly_close.llm.cache import CACHE_PATH as LLM_CACHE_PATH
from weekly_close.paths import GRAPHS_DIR, OUTPUT_DIR
from weekly_close.report.summary import Move, week_summary_section
from weekly_close.report.context import price_context_lines
from weekly_close.report.risk import annualized_volatility, max_drawdown
from weekly_close.report.upcoming import coming_up_section, upcoming_events
from weekly_close.seen_news import SeenNews, load_seen, save_seen
from weekly_close.storage import save_report, save_report_file
from weekly_close.world import build_world_markets_section


def _parse_forecast_json(ai_text: str) -> dict | None:
    """Parse the LLM's JSON forecast, tolerating surrounding text or ``` fences."""
    candidates = [ai_text]
    first, last = ai_text.find("{"), ai_text.rfind("}")
    if first != -1 and last > first:
        candidates.append(ai_text[first : last + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def format_percentage(value: float | None) -> str:
    if value is None:
        return "N/A"
    # yfinance sometimes returns a fraction (0.02 -> 2%) or a percent number (2.0 -> 2%).
    try:
        v = float(value)
    except Exception:
        return "N/A"
    if v > 1:
        percent = v
    else:
        percent = v * 100
    return f"{percent:.2f}%"


def format_fraction(value: float | None, signed: bool = False) -> str:
    """Format a value that is known to be a fraction (0.02 == 2%)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "N/A"
    return f"{v * 100:+.2f}%" if signed else f"{v * 100:.2f}%"


def format_currency(value: float | None, currency: str | None = None) -> str:
    if value is None:
        return "N/A"
    amount = f"{value:,.2f}"
    return f"{amount} {currency}" if currency else amount


def format_number(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.2f}"


def format_compact(value: float | None, unit: str | None = None) -> str:
    """Format large numbers readably: 31.8B, 620.4K."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "N/A"
    for threshold, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= threshold:
            text = f"{v / threshold:.1f}{suffix}"
            break
    else:
        text = f"{v:.0f}"
    return f"{text} {unit}" if unit else text


def format_ratio(value: float | None) -> str:
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return "N/A"


def _has_value(value) -> bool:
    """False for empty values and the "N/A" placeholder company_data uses."""
    return value not in (None, "", "N/A")


def _short_summary(text: str | None, max_chars: int = 240) -> str | None:
    """First sentence of a company description, capped in length."""
    if not text:
        return None
    first = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]
    return first if len(first) <= max_chars else first[: max_chars - 3].rstrip() + "..."


def summarize_analyst_ratings(records: list[dict]) -> str | None:
    """Summarise yfinance's buy/hold/sell counts (latest period) into one line."""
    for record in records or []:
        if "strongBuy" not in record and "buy" not in record:
            continue
        if str(record.get("period", "0m")) != "0m":
            continue
        buy = int(record.get("strongBuy") or 0) + int(record.get("buy") or 0)
        hold = int(record.get("hold") or 0)
        sell = int(record.get("sell") or 0) + int(record.get("strongSell") or 0)
        total = buy + hold + sell
        if total == 0:
            return None
        return f"{buy} buy · {hold} hold · {sell} sell ({total} analysts)"
    return None


# Releases fetched per stock, and how they are shown: everything from the last
# PRESS_RELEASE_RECENT_DAYS days (at most PRESS_RELEASE_MAX_SHOWN), otherwise the
# latest one if it is less than PRESS_RELEASE_STALE_DAYS old.
PRESS_RELEASE_FETCH_LIMIT = 5
PRESS_RELEASE_MAX_SHOWN = 5
PRESS_RELEASE_RECENT_DAYS = 30
PRESS_RELEASE_STALE_DAYS = 180


def press_release_lines(releases: list[dict], now=None) -> list[str]:
    """Markdown bullets for a company's press releases, newest first."""
    from datetime import datetime, timedelta, timezone

    now = now or datetime.now(timezone.utc)

    dated = []
    for release in releases:
        try:
            published = datetime.fromisoformat(release.get("pubDate") or "")
        except ValueError:
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        dated.append((published, release))
    dated.sort(key=lambda pair: pair[0], reverse=True)

    recent = [pair for pair in dated if now - pair[0] <= timedelta(days=PRESS_RELEASE_RECENT_DAYS)]
    if recent:
        shown, prefix = recent[:PRESS_RELEASE_MAX_SHOWN], ""
    elif dated and now - dated[0][0] <= timedelta(days=PRESS_RELEASE_STALE_DAYS):
        shown, prefix = dated[:1], f"Nothing in the last {PRESS_RELEASE_RECENT_DAYS} days. Latest: "
    else:
        return []

    lines = []
    for published, release in shown:
        title = release.get("title") or "(no title)"
        link = release.get("link")
        text = f"[{title}]({link})" if link else title
        if release.get("type") == "FinancialReport":
            text += " *(financial report)*"
        lines.append(f"- {prefix}{published.date().isoformat()} · {text}")
    return lines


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
    from datetime import date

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


def build_coming_up(tickers: Iterable[str], today=None) -> str:
    """The "Coming up" section; never raises, a ticker without data is skipped."""
    from datetime import date

    records = {}
    for ticker in tickers:
        try:
            records[ticker] = fetch_earnings_calendar(ticker, max_items=3)
        except Exception:
            continue
    return coming_up_section(upcoming_events(records, today or date.today()))


def build_index_summary() -> str:
    lines = []
    for name, symbol in INDEX_SYMBOLS.items():
        best_symbol, best_history = _select_best_index_history(name, symbol)
        label = INDEX_LABELS.get(name, name.title())
        if best_history is None:
            lines.append(f"- {label} ({INDEX_SYMBOL_NAMES.get(symbol, symbol)}): data unavailable")
            continue

        performance = summarize_performance(best_history)
        lines.append(
            f"- {label} ({INDEX_SYMBOL_NAMES.get(best_symbol, best_symbol)}): "
            f"today {format_fraction(performance.get('today'), signed=True)}, "
            f"1 week {format_fraction(performance.get('one_week'), signed=True)}, "
            f"6 months {format_fraction(performance.get('six_months'), signed=True)}"
        )

        graph_path = plot_recent_history(best_history, best_symbol)
        if graph_path:
            lines.append("")
            lines.append(f"![{best_symbol} last 30 days]({graph_path})")
            lines.append("")

    return "\n".join(lines)


def build_week_summary(tickers: Iterable[str]) -> str:
    """"The week in two minutes" section; empty if the data can't be fetched."""
    try:
        indexes = []
        benchmark = None
        for name, symbol in INDEX_SYMBOLS.items():
            best_symbol, history = _select_best_index_history(name, symbol)
            if history is None:
                continue
            label = INDEX_SYMBOL_NAMES.get(best_symbol, best_symbol)
            performance = summarize_performance(history)
            indexes.append(Move(label, performance.get("one_week"), performance.get("six_months")))
            if name == "swedish":
                benchmark = label

        stocks = []
        for ticker in tickers:
            performance = summarize_performance(fetch_stock_data(ticker, 180))
            stocks.append(Move(ticker, performance.get("one_week"), performance.get("six_months")))
        return week_summary_section(indexes, stocks, benchmark)
    except Exception as exc:  # The summary is a bonus; never lose the report over it.
        print(f"Warning: could not build the week summary: {exc}")
        return ""


# English names, independent of the computer's locale setting.
_DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def last_trading_day(day: date) -> date:
    """The weekday on or before ``day``: Friday for a weekend report.

    Exchange holidays are not known here, so on a holiday this names the
    holiday itself; the prices are still the latest available.
    """
    while day.weekday() >= 5:  # Saturday or Sunday
        day -= timedelta(days=1)
    return day


def build_markdown_header(date_str: str) -> str:
    """Title with the ISO week, then the price date and generation time.

    ``date_str`` is the generation time, ``YYYY-MM-DD HH:MM:SS``.
    """
    generated = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S")
    week_year, week, _ = generated.date().isocalendar()
    prices = last_trading_day(generated.date())
    price_text = f"{_DAY_NAMES[prices.weekday()]} {prices.day} {_MONTH_NAMES[prices.month - 1]} {prices.year}"
    return (
        f"# The Weekly Close: week {week}, {week_year}\n\n"
        f"*Prices as of {price_text} · generated {generated:%Y-%m-%d %H:%M}*\n\n"
    )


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


def build_markdown_section(
    ticker: str, include_forecast: bool = False, seen: SeenNews | None = None
) -> str:
    history = fetch_stock_data(ticker, 180)
    metrics = fetch_stock_metrics(ticker)
    lines = [f"## {ticker}", ""]

    if history is None:
        return f"## {ticker}\n\nUnable to fetch price history."

    currency = metrics.get("currency")
    performance = summarize_performance(history)
    lines.append("### Performance")
    lines.append("")
    lines.append(f"- Today: {format_fraction(performance.get('today'), signed=True)}")
    lines.append(f"- 1 week: {format_fraction(performance.get('one_week'), signed=True)}")
    lines.append(f"- 6 months: {format_fraction(performance.get('six_months'), signed=True)}")
    lines.append("")
    lines.append(f"**Last close:** {format_currency(history['Close'].dropna().iloc[-1], currency)}")
    lines.append("")
    context = price_context_lines(history, metrics)
    if context:
        lines.extend(context)
        lines.append("")

    graph_path = plot_recent_history(history, ticker)
    if graph_path:
        lines.append("### Recent price chart")
        lines.append("")
        lines.append(f"![{ticker} last 30 days]({graph_path})")
        lines.append("")

    lines.append("### Metrics")
    lines.append("")
    lines.append(f"- P/E ratio: {format_ratio(metrics.get('pe_ratio'))}")
    lines.append(f"- Forward P/E: {format_ratio(metrics.get('forward_pe'))}")
    lines.append(f"- PEG ratio: {format_ratio(metrics.get('peg_ratio'))}")
    lines.append(f"- EPS: {format_currency(metrics.get('eps'), currency)}")
    lines.append(f"- Dividend yield: {format_fraction(metrics.get('dividend_yield'))}")
    lines.append(f"- Market cap: {format_compact(metrics.get('market_cap'), currency)}")
    lines.append(f"- Beta: {format_ratio(metrics.get('beta'))}")
    lines.append(
        f"- 52-week range: {format_currency(metrics.get('fifty_two_week_low'))}"
        f" – {format_currency(metrics.get('fifty_two_week_high'), currency)}"
    )
    lines.append(f"- Average volume: {format_compact(metrics.get('average_volume'))} shares/day")
    lines.append(f"- Volatility (6 months, yearly rate): {format_fraction(annualized_volatility(history))}")
    lines.append(f"- Largest fall from a high (6 months): {format_fraction(max_drawdown(history), signed=True)}")
    lines.append("")

    news = fetch_ticker_news(ticker, max_items=3)
    if news:
        lines.append("### Recent news")
        lines.append("")
        lines.extend(news_lines(ticker, news, seen))
        lines.append("")

    snapshot = fetch_company_snapshot(ticker)

    # The company's own press releases, found on Cision by company name (Yahoo's
    # news feed is often empty). Full text is only needed for the AI forecast.
    search_name = company_search_name(snapshot.get("name"))
    press_releases = (
        fetch_company_press_releases(
            search_name, ticker=ticker, max_items=PRESS_RELEASE_FETCH_LIMIT, fetch_content=include_forecast
        )
        if search_name
        else []
    )
    press_lines = press_release_lines(press_releases)
    if press_lines:
        lines.append("### Press releases")
        lines.append("")
        lines.extend(press_lines)
        lines.append("")
    facts = [snapshot.get(key) for key in ("sector", "industry", "country", "website")]
    facts = [str(fact) for fact in facts if _has_value(fact)]
    business_summary = snapshot.get("long_business_summary")
    summary = _short_summary(business_summary) if _has_value(business_summary) else None
    if facts or summary:
        lines.append("### Company")
        lines.append("")
        if facts:
            lines.append(" · ".join(facts))
            lines.append("")
        if summary:
            lines.append(summary)
            lines.append("")

    ownership = fetch_basic_ownership_info(ticker)
    inst = ownership.get("institutional_percent")
    ins = ownership.get("insider_percent")
    major = ownership.get("major_holders")
    if major in ("", [], "N/A"):
        major = None
    if inst is not None or ins is not None or major is not None:
        lines.append("### Ownership")
        lines.append("")
        lines.append(f"- Institutions: {format_fraction(inst)}")
        lines.append(f"- Insiders: {format_fraction(ins)}")
        if major is not None:
            lines.append(f"- Major holders: {major}")
        lines.append("")

    insider_transactions = fetch_insider_transactions(ticker, max_items=3)
    if insider_transactions:
        lines.append("### Insider activity")
        lines.append("")
        for tx in insider_transactions:
            owner = _pick_value(tx, "Insider", "insider", "Name", "name") or "unknown"
            transaction = _pick_value(tx, "Transaction", "transaction", "TransactionType", "transactionType") or "unknown"
            shares = _pick_value(tx, "Shares", "shares", "SharesTraded", "sharesTraded") or "N/A"
            value = _pick_value(tx, "Value", "value", "Cost", "cost") or "N/A"
            lines.append(f"- {owner}: {transaction} ({shares} shares, {value})")
        lines.append("")

    # yfinance returns buy/hold/sell counts per period, not per-firm notes.
    ratings = summarize_analyst_ratings(fetch_analyst_recommendations(ticker, max_items=3))
    if ratings:
        lines.append("### Analyst ratings")
        lines.append("")
        lines.append(f"- {ratings}")
        lines.append("")

    earnings_lines = [
        line for item in fetch_earnings_calendar(ticker, max_items=3) for line in _earnings_lines(item)
    ]
    if earnings_lines:
        lines.append("### Earnings calendar")
        lines.append("")
        lines.extend(f"- {line}" for line in earnings_lines)
        lines.append("")

    if include_forecast:
        try:
            # Press release headlines and text give the LLM the company's own news.
            press_texts = [pr["content"] for pr in press_releases if pr.get("content")]
            llm_news = list(news) + [
                {"title": pr.get("title"), "publisher": "company press release"} for pr in press_releases
            ]
            ai_text = generate_ai_forecast(
                ticker,
                metrics,
                performance,
                llm_news,
                ownership,
                prior_texts=press_texts,
                cache_path=LLM_CACHE_PATH,
            )
            # Try to parse structured JSON from the LLM so we can reliably render sections.
            parsed = _parse_forecast_json(ai_text)

            lines.append("### AI forecast")
            lines.append("")
            if parsed:
                def _field(name: str) -> str:
                    value = parsed.get(name) or parsed.get(name.lower()) or ""
                    if isinstance(value, list):
                        value = " ".join(str(item) for item in value)
                    return str(value)

                summary = _field("Summary")
                strengths = _field("Strengths")
                risks = _field("Risks")
                outlook = _field("Outlook")

                if summary:
                    lines.append(f"**Summary:** {summary}")
                if strengths:
                    lines.append("")
                    lines.append("**Strengths:**")
                    lines.append(strengths)
                if risks:
                    lines.append("")
                    lines.append("**Risks:**")
                    lines.append(risks)
                if outlook:
                    lines.append("")
                    lines.append("**Outlook:**")
                    lines.append(outlook)

                lines.append("")
            else:
                # Fallback: try to heuristically extract the 'Risks' paragraph
                # Look for a 'Risks:' label and take the following 1-2 sentences
                risks = None
                m = re.search(r"(?i)(Risks?:\s*)([\s\S]{20,500})", ai_text)
                if m:
                    sents = re.split(r"(?<=[.!?])\s+", m.group(2).strip())
                    risks = " ".join(sents[:2]).strip()

                lines.append(ai_text)
                if risks:
                    lines.append("")
                    lines.append("**Extracted Risks (heuristic):**")
                    lines.append(risks)
                lines.append("")
        except LLMUnavailableError:
            lines.append("### AI forecast")
            lines.append("")
            lines.append(
                "AI forecast unavailable right now. The report still includes the latest market data and ownership summary."
            )
            lines.append("")

    return "\n".join(lines)


def _warn(message: str) -> None:
    print(f"Warning: {message}", file=sys.stderr)


def _build_section_safely(ticker: str, include_forecast: bool, seen: SeenNews | None = None) -> str:
    """Build one stock's section; an unexpected error affects only that stock.

    Data sources (yfinance, Cision, the LLM) fail in many small ways. One bad
    ticker or a changed response shape should not cost the whole report.
    """
    try:
        return build_markdown_section(ticker, include_forecast=include_forecast, seen=seen)
    except Exception as exc:
        _warn(f"{ticker} section failed: {exc!r}")
        return (
            f"## {ticker}\n\n"
            "This stock could not be processed for this report "
            f"({type(exc).__name__}). The other sections are unaffected."
        )


# Stocks fetched at the same time. Each makes about ten network calls; a few
# in parallel cut the run time without looking like a burst to Yahoo.
STOCK_WORKERS = 4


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

    with ThreadPoolExecutor(max_workers=STOCK_WORKERS) as pool:
        list(pool.map(fetch, tickers))


def generate_daily_report(connection, tickers: Iterable[str], include_forecast: bool = True) -> str:
    tickers = list(tickers)
    with yahoo.run_cache():
        return _generate_report(connection, tickers, include_forecast)


def _generate_report(connection, tickers: list[str], include_forecast: bool) -> str:
    from datetime import datetime

    prefetch_prices(tickers)
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report_lines = [build_markdown_header(date_str)]
    summary = build_week_summary(tickers)
    if summary:
        report_lines.append(summary)
    report_lines.append(build_world_markets_section())
    report_lines.append("")
    report_lines.append("## Index summary")
    report_lines.append("")
    try:
        report_lines.append(build_index_summary())
    except Exception as exc:
        _warn(f"index summary failed: {exc!r}")
        report_lines.append("Index data is unavailable for this report.")
    report_lines.append("")
    coming_up = build_coming_up(tickers)
    if coming_up:
        report_lines.append(coming_up)

    report_lines.append("## Watchlist")
    report_lines.append("")
    overview = build_watchlist_overview(tickers)
    if overview:
        report_lines.append(overview)
        report_lines.append("")

    if not tickers:
        report_lines.append("No watched tickers found. Add a ticker to begin.")
        report = "\n".join(report_lines)
        report_path = save_markdown_report(connection, report, date_str)
        return report_path

    seen = load_seen()
    with ThreadPoolExecutor(max_workers=STOCK_WORKERS) as pool:
        sections = list(
            pool.map(lambda ticker: _build_section_safely(ticker, include_forecast=include_forecast, seen=seen), tickers)
        )
    # SQLite connections belong to one thread, so sections are saved here.
    for ticker, section in zip(tickers, sections):
        save_report(connection, ticker, section)
        report_lines.append(section)
        report_lines.append("")

    report = "\n".join(report_lines)
    report_path = save_markdown_report(connection, report, date_str)
    _save_seen_safely(seen)
    return report_path


def news_lines(ticker: str, news: list[dict], seen: SeenNews | None = None) -> list[str]:
    """News bullets: items no earlier report showed come first, marked **New**.

    The items are remembered in ``seen`` so the next report can tell them apart.
    """
    from datetime import date

    new, earlier = seen.split(ticker, news) if seen is not None else ([], list(news))
    lines = []
    for item, is_new in [(n, True) for n in new] + [(n, False) for n in earlier]:
        title = item.get("title") or "(no title)"
        publisher = item.get("publisher", "unknown")
        link = item.get("link") or ""
        marker = "**New** · " if is_new else ""
        lines.append(f"- {marker}[{title}]({link}) — {publisher}")
    if seen is not None:
        seen.remember(ticker, news, date.today())
    return lines


def _save_seen_safely(seen: SeenNews) -> None:
    """Store which news this report showed; a failure must not lose the report."""
    from datetime import date

    try:
        seen.prune(date.today())
        save_seen(seen)
    except OSError as exc:
        print(f"Warning: could not save the seen-news state: {exc}")


# Report files are output/weekly_close_<date>_<time>.md. Reports written before
# the rename are named daily_report_*.md; the CLI still finds those.
REPORT_FILE_PREFIX = "weekly_close_"
LEGACY_REPORT_FILE_PREFIX = "daily_report_"


def save_markdown_report(connection, report_text: str, date_str: str) -> str:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = date_str.replace(":", "-").replace(" ", "_")
    report_path = OUTPUT_DIR / f"{REPORT_FILE_PREFIX}{safe_name}.md"
    report_path.write_text(report_text, encoding="utf-8")
    save_report_file(
        connection,
        str(report_path.resolve()),
        report_text,
        description=f"Report generated {date_str}",
    )
    return str(report_path.resolve())


def _overview_row(ticker: str) -> dict | None:
    """Last close and performance for one stock, or None without price data."""
    history = fetch_stock_data(ticker, 180)
    if history is None or history.empty or "Close" not in history.columns:
        return None
    closes = history["Close"].dropna()
    if closes.empty:
        return None
    performance = summarize_performance(history)
    return {
        "ticker": ticker,
        "last": float(closes.iloc[-1]),
        "currency": fetch_stock_metrics(ticker).get("currency"),
        "one_week": performance.get("one_week"),
        "six_months": performance.get("six_months"),
    }


def build_watchlist_overview(tickers: Iterable[str]) -> str:
    """A table of every stock's recent moves, best week first, for a quick read.

    Stocks without price data are listed after the table. Never raises.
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
    if not rows and not missing:
        return ""

    def week_key(row: dict) -> float:
        value = row["one_week"]
        return float(value) if value is not None else float("-inf")

    rows.sort(key=week_key, reverse=True)
    lines = ["### At a glance", ""]
    if rows:
        lines.append("| Stock | Last close | 1 week | 6 months |")
        lines.append("| --- | ---: | ---: | ---: |")
        for row in rows:
            lines.append(
                f"| [{row['ticker']}](#{_heading_anchor(row['ticker'])}) | "
                f"{format_currency(row['last'], row['currency'])} | "
                f"{format_fraction(row['one_week'], signed=True)} | "
                f"{format_fraction(row['six_months'], signed=True)} |"
            )
    if missing:
        lines.append("")
        lines.append(f"No price data: {', '.join(missing)}.")
    return "\n".join(lines)


def _heading_anchor(heading: str) -> str:
    """GitHub-style anchor for a Markdown heading: lower case, punctuation dropped."""
    anchor = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return anchor.replace(" ", "-")
