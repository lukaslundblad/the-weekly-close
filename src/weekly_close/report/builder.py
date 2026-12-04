"""Builds the Markdown report: index summary, one section per stock, charts."""
from __future__ import annotations
import json
import re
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
from weekly_close.llm.client import LLMUnavailableError, generate_ai_forecast, is_llm_enabled
from weekly_close.market_data import (
    INDEX_SYMBOLS,
    fetch_history,
    fetch_index_data,
    fetch_stock_data,
    fetch_stock_metrics,
    summarize_performance,
)
from weekly_close.news.cision import fetch_article_text, fetch_company_press_releases
from weekly_close.paths import GRAPHS_DIR, OUTPUT_DIR
from weekly_close.storage import save_report, save_report_file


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


def build_stock_section(ticker: str, include_forecast: bool = False) -> str:
    history = fetch_stock_data(ticker, 180)
    metrics = fetch_stock_metrics(ticker)
    lines = [f"=== {ticker} ==="]

    if history is None:
        return f"{ticker}: unable to fetch price history."

    performance = summarize_performance(history)
    lines.append(
        f"Performance: today {format_percentage(performance.get('today'))}, "
        f"1 week {format_percentage(performance.get('one_week'))}, "
        f"6 months {format_percentage(performance.get('six_months'))}"
    )
    lines.append(
        f"Last close: {format_currency(history['Close'].dropna().iloc[-1])}"
    )
    lines.append(
        f"5-year graph data: 5-year history available via yfinance" if fetch_history(ticker, period="5y") is not None else "5-year data unavailable"
    )
    lines.append(
        f"1-month graph data: 1-month history available via yfinance" if fetch_history(ticker, period="1mo") is not None else "1-month data unavailable"
    )

    lines.append("Metrics:")
    lines.append(f"- P/E ratio: {metrics.get('pe_ratio') if metrics.get('pe_ratio') is not None else 'N/A'}")
    lines.append(f"- Forward P/E: {metrics.get('forward_pe') if metrics.get('forward_pe') is not None else 'N/A'}")
    lines.append(f"- PEG ratio: {metrics.get('peg_ratio') if metrics.get('peg_ratio') is not None else 'N/A'}")
    lines.append(f"- EPS: {format_currency(metrics.get('eps'))}")
    lines.append(f"- Dividend yield: {format_percentage(metrics.get('dividend_yield'))}")
    lines.append(f"- Market cap: {format_number(metrics.get('market_cap'))}")
    lines.append(f"- Beta: {format_number(metrics.get('beta'))}")
    lines.append(f"- 52w low/high: {format_currency(metrics.get('fifty_two_week_low'))} / {format_currency(metrics.get('fifty_two_week_high'))}")
    lines.append(f"- Average volume: {format_number(metrics.get('average_volume'))}")

    if include_forecast:
        lines.append("AI forecast summary:")
        lines.append(
            "- This section generates a short AI-driven forecast based on recent data. "
            "It is not investment advice."
        )

    return "\n".join(lines)


def build_markdown_header(date_str: str) -> str:
    return f"# The Weekly Close: market report\n\n*Generated: {date_str}*\n\n"


def plot_recent_history(history, ticker: str, days: int = 30) -> str | None:
    try:
        import matplotlib.pyplot as plt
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
    color = "#1a7f37" if subset.iloc[-1] >= subset.iloc[0] else "#cf222e"
    fig, ax = plt.subplots(figsize=(6, 2.2))
    ax.plot(subset.index, subset.values, color=color, linewidth=1.8)
    ax.fill_between(subset.index, subset.values, subset.min(), color=color, alpha=0.08)
    ax.set_title(f"{ticker} · last {len(subset)} trading days", fontsize=9, loc="left")
    ax.tick_params(labelsize=7)
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(image_path, dpi=150)
    plt.close(fig)

    # Relative to the report file, which is written to OUTPUT_DIR.
    return (Path(GRAPHS_DIR.name) / image_name).as_posix()


def build_markdown_section(ticker: str, include_forecast: bool = False) -> str:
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
    lines.append(f"- Dividend yield: {format_percentage(metrics.get('dividend_yield'))}")
    lines.append(f"- Market cap: {format_compact(metrics.get('market_cap'), currency)}")
    lines.append(f"- Beta: {format_ratio(metrics.get('beta'))}")
    lines.append(
        f"- 52-week range: {format_currency(metrics.get('fifty_two_week_low'))}"
        f" – {format_currency(metrics.get('fifty_two_week_high'), currency)}"
    )
    lines.append(f"- Average volume: {format_compact(metrics.get('average_volume'))} shares/day")
    lines.append("")

    news = fetch_ticker_news(ticker, max_items=3)
    if news:
        lines.append("### Recent news")
        lines.append("")
        for n in news:
            title = n.get("title") or "(no title)"
            publisher = n.get("publisher", "unknown")
            link = n.get("link") or ""
            lines.append(f"- [{title}]({link}) — {publisher}")
        lines.append("")

    snapshot = fetch_company_snapshot(ticker)
    facts = [snapshot.get(key) for key in ("sector", "industry", "country", "website")]
    facts = [str(fact) for fact in facts if fact]
    summary = _short_summary(snapshot.get("long_business_summary"))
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

    earnings_calendar = fetch_earnings_calendar(ticker, max_items=3)
    if earnings_calendar:
        lines.append("### Earnings calendar")
        lines.append("")
        for item in earnings_calendar:
            event = _pick_value(item, "Earnings Date", "earningsDate", "Date", "date") or "N/A"
            lines.append(f"- {event}")
        lines.append("")

    if include_forecast:
        try:
            # Gather recent press releases to provide context for the LLM prompt
            press_releases = fetch_company_press_releases(ticker, max_items=3)
            press_texts = []
            for pr in press_releases:
                link = pr.get('link')
                if link:
                    text = fetch_article_text(link)
                    if text:
                        press_texts.append(text)

            ai_text = generate_ai_forecast(
                ticker, metrics, performance, news, ownership, prior_texts=press_texts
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


def generate_daily_report(connection, tickers: Iterable[str], include_forecast: bool = True) -> str:
    from datetime import datetime

    date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report_lines = [build_markdown_header(date_str)]
    report_lines.append("## Index summary")
    report_lines.append("")
    report_lines.append(build_index_summary())
    report_lines.append("")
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

    for ticker in tickers:
        section = build_markdown_section(ticker, include_forecast=include_forecast)
        save_report(connection, ticker, section)
        report_lines.append(section)
        report_lines.append("")

    report = "\n".join(report_lines)
    report_path = save_markdown_report(connection, report, date_str)
    return report_path


def save_markdown_report(connection, report_text: str, date_str: str) -> str:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = date_str.replace(":", "-").replace(" ", "_")
    report_path = OUTPUT_DIR / f"daily_report_{safe_name}.md"
    report_path.write_text(report_text, encoding="utf-8")
    save_report_file(
        connection,
        str(report_path.resolve()),
        report_text,
        description=f"Daily report generated {date_str}",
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
