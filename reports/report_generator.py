from __future__ import annotations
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
from news.news_fetcher import fetch_ticker_news, fetch_basic_ownership_info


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


def build_index_summary() -> str:
    lines = []
    for name, symbol in INDEX_SYMBOLS.items():
        # Try the primary symbol first; for some exchanges Yahoo may use alternate tickers.
        symbols_to_try = [symbol]
        if name == "swedish":
            symbols_to_try = ["^OMXS30", "^OMX", "^OMXSPI"] + symbols_to_try

        history = None
        used_symbol = None
        for s in symbols_to_try:
            history = fetch_index_data(s, 180)
            if history is not None:
                used_symbol = s
                break

        if history is None:
            lines.append(f"- {name.title()} ({symbol}): data unavailable")
            continue

        performance = summarize_performance(history)
        lines.append(
            f"- {name.title()} ({used_symbol}): today {format_percentage(performance.get('today'))}, "
            f"1 week {format_percentage(performance.get('one_week'))}, "
            f"6 months {format_percentage(performance.get('six_months'))}"
        )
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
            "- Denna sektion genererar en kort AI-driven prognos på hur aktien kan bete sig baserat "
            "på senaste data. Den är inte en köp- eller säljrekommendation."
        )

    return "\n".join(lines)


def build_markdown_header(date_str: str) -> str:
    return f"# StrattonOakbot daily report\n\n*Generated: {date_str}*\n\n"


def build_markdown_section(ticker: str, include_forecast: bool = False) -> str:
    history = fetch_stock_data(ticker, 180)
    metrics = fetch_stock_metrics(ticker)
    lines = [f"## {ticker}", ""]

    if history is None:
        return f"## {ticker}\n\nUnable to fetch price history."

    performance = summarize_performance(history)
    lines.append("### Performance")
    lines.append("")
    lines.append(
        f"- Today: {format_percentage(performance.get('today'))}"
    )
    lines.append(
        f"- 1 week: {format_percentage(performance.get('one_week'))}"
    )
    lines.append(
        f"- 6 months: {format_percentage(performance.get('six_months'))}"
    )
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

    if include_forecast:
        lines.append("### AI forecast summary")
        lines.append("")
        lines.append(
            "Denna sektion genererar en kort AI-driven prognos baserat på senaste data. "
            "Det är inte en köp- eller säljrekommendation."
        )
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

    ownership = fetch_basic_ownership_info(ticker)
    lines.append("### Ownership summary")
    lines.append("")
    lines.append(f"- Institutions: {ownership.get('institutional_percent') or 'N/A'}")
    lines.append(f"- Insiders: {ownership.get('insider_percent') or 'N/A'}")
    lines.append(f"- Major holders: {ownership.get('major_holders') or 'N/A'}")

    return "\n".join(lines)


def generate_daily_report(connection, tickers: Iterable[str], include_forecast: bool = False) -> str:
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
        str(report_path),
        report_text,
        description=f"Daily report generated {date_str}",
    )
    return str(report_path)
