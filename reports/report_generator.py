from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Iterable
from db.database import save_report, save_report_file
from fetchers.data_fetcher import (
    INDEX_SYMBOLS,
    fetch_index_data,
    fetch_stock_data,
    fetch_stock_metrics,
    fetch_history,
    summarize_performance,
)
from news.news_fetcher import (
    fetch_ticker_news,
    fetch_basic_ownership_info,
    fetch_company_snapshot,
    fetch_insider_transactions,
    fetch_analyst_recommendations,
    fetch_earnings_calendar,
)
from news.news_miner import fetch_company_press_releases, fetch_article_text
from llm.llm_client import generate_ai_forecast, is_llm_enabled, LLMUnavailableError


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


def format_currency(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"${value:,.2f}"


def format_number(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.2f}"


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
        if best_history is None:
            lines.append(f"- {name.title()} ({symbol}): data unavailable")
            continue

        performance = summarize_performance(best_history)
        lines.append(
            f"- {name.title()} ({best_symbol}): today {format_percentage(performance.get('today'))}, "
            f"1 week {format_percentage(performance.get('one_week'))}, "
            f"6 months {format_percentage(performance.get('six_months'))}"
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
    return f"# StrattonOakbot daily report\n\n*Generated: {date_str}*\n\n"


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

    graph_dir = Path("reports") / "graphs"
    graph_dir.mkdir(parents=True, exist_ok=True)
    safe_ticker = re.sub(r"[^A-Za-z0-9_.-]+", "_", ticker)
    image_name = f"{safe_ticker}_last_{len(subset)}d.png"
    image_path = graph_dir / image_name

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(subset.index, subset.values, marker="o", linewidth=1.5)
    ax.set_title(f"{ticker} Close Price — Last {len(subset)} Days")
    ax.set_xlabel("Date")
    ax.set_ylabel("Close price")
    ax.grid(True, linestyle="--", alpha=0.5)
    fig.tight_layout()
    fig.savefig(image_path, dpi=150)
    plt.close(fig)

    return (Path("graphs") / image_name).as_posix()


def build_markdown_section(ticker: str, include_forecast: bool = False) -> str:
    history = fetch_stock_data(ticker, 180)
    metrics = fetch_stock_metrics(ticker)
    lines = [f"## {ticker}", ""]

    if history is None:
        return f"## {ticker}\n\nUnable to fetch price history."

    performance = summarize_performance(history)
    lines.append("### Performance")
    lines.append("")
    lines.append(f"- Today: {format_percentage(performance.get('today'))}")
    lines.append(f"- 1 week: {format_percentage(performance.get('one_week'))}")
    lines.append(f"- 6 months: {format_percentage(performance.get('six_months'))}")
    lines.append("")
    lines.append(f"**Last close:** {format_currency(history['Close'].dropna().iloc[-1])}")
    lines.append("")
    lines.append("### Data availability")
    lines.append("")
    lines.append(
        f"- 5-year history: {'available' if fetch_history(ticker, period='5y') is not None else 'unavailable'}"
    )
    lines.append(
        f"- 1-month history: {'available' if fetch_history(ticker, period='1mo') is not None else 'unavailable'}"
    )
    lines.append("")

    graph_path = plot_recent_history(history, ticker)
    if graph_path:
        lines.append("### Recent price chart")
        lines.append("")
        lines.append(f"![{ticker} last 30 days]({graph_path})")
        lines.append("")

    lines.append("### Metrics")
    lines.append("")
    lines.append(f"- P/E ratio: {metrics.get('pe_ratio') if metrics.get('pe_ratio') is not None else 'N/A'}")
    lines.append(f"- Forward P/E: {metrics.get('forward_pe') if metrics.get('forward_pe') is not None else 'N/A'}")
    lines.append(f"- PEG ratio: {metrics.get('peg_ratio') if metrics.get('peg_ratio') is not None else 'N/A'}")
    lines.append(f"- EPS: {format_currency(metrics.get('eps'))}")
    lines.append(f"- Dividend yield: {format_percentage(metrics.get('dividend_yield'))}")
    lines.append(f"- Market cap: {format_number(metrics.get('market_cap'))}")
    lines.append(f"- Beta: {format_number(metrics.get('beta'))}")
    lines.append(
        f"- 52w low/high: {format_currency(metrics.get('fifty_two_week_low'))} / {format_currency(metrics.get('fifty_two_week_high'))}"
    )
    lines.append(f"- Average volume: {format_number(metrics.get('average_volume'))}")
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
    lines.append("### Company snapshot")
    lines.append("")
    lines.append(f"- Sector: {snapshot.get('sector') or 'N/A'}")
    lines.append(f"- Industry: {snapshot.get('industry') or 'N/A'}")
    lines.append(f"- Website: {snapshot.get('website') or 'N/A'}")
    lines.append(f"- Country: {snapshot.get('country') or 'N/A'}")
    lines.append(f"- Summary: {snapshot.get('long_business_summary') or 'N/A'}")
    lines.append("")

    ownership = fetch_basic_ownership_info(ticker)
    lines.append("### Ownership summary")
    lines.append("")
    # Explicitly format ownership fields to avoid empty sections
    inst = ownership.get('institutional_percent')
    ins = ownership.get('insider_percent')
    major = ownership.get('major_holders')
    lines.append(f"- Institutions: {inst if inst is not None else 'N/A'}")
    lines.append(f"- Insiders: {ins if ins is not None else 'N/A'}")
    lines.append(f"- Major holders: {major if major not in (None, '', []) else 'N/A'}")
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

    analyst_recommendations = fetch_analyst_recommendations(ticker, max_items=3)
    # Always include the analyst notes section; show placeholder when empty
    lines.append("### Analyst notes")
    lines.append("")
    if analyst_recommendations:
        for rec in analyst_recommendations:
            firm = _pick_value(rec, "Firm", "firm") or "unknown"
            action = _pick_value(rec, "To Grade", "toGrade", "Action", "action") or "N/A"
            target = _pick_value(rec, "Target Price", "targetPrice", "Price Target", "priceTarget") or "N/A"
            lines.append(f"- {firm}: {action}; target {target}")
    else:
        lines.append("- No analyst recommendations available.")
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
    report_lines.append("## Portfolio summary")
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
    reports_dir = Path("reports")
    reports_dir.mkdir(parents=True, exist_ok=True)
    safe_name = date_str.replace(":", "-").replace(" ", "_")
    report_path = reports_dir / f"daily_report_{safe_name}.md"
    report_path.write_text(report_text, encoding="utf-8")
    save_report_file(
        connection,
        str(report_path.resolve()),
        report_text,
        description=f"Daily report generated {date_str}",
    )
    return str(report_path.resolve())
