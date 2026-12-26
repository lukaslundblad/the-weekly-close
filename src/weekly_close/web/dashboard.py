"""The web edition's dashboard: every stock's numbers over all stored weeks.

Built from the ``report.json`` each week folder already keeps, so it needs
no extra state. Pick a measure and see one small chart per stock, oldest
week on the left; the page is plain SVG and a little JavaScript, like the
week pages' charts (no library, no network).
"""
from __future__ import annotations

from weekly_close.report.model import WeeklyReport

# (key, label, kind): what can be picked. "percent" values are fractions.
MEASURES = (
    ("last_close", "Last close", "price"),
    ("one_week", "Change in the week", "percent"),
    ("pe_ratio", "P/E", "ratio"),
    ("ev_to_ebit", "EV/EBIT", "ratio"),
    ("roic", "ROIC", "percent"),
    ("operating_margin", "Operating margin", "percent"),
    ("momentum_12_1", "Momentum (12-1 months)", "percent"),
    ("volatility", "Volatility (6 months)", "percent"),
    ("dividend_yield", "Dividend yield", "percent"),
    ("short_interest", "Short interest", "percent"),
)


def _value(stock, key: str) -> float | None:
    if key == "last_close":
        return stock.last_close
    if key == "one_week":
        return stock.performance.one_week
    if key == "short_interest":
        if stock.short_interest is None:
            return None
        return stock.short_interest.percent or 0.0
    return getattr(stock.metrics, key, None)


def _in_new_shares(ordered: list[tuple[str, WeeklyReport]], stocks: dict[str, dict]) -> None:
    """Closes from before a share split are divided by its ratio, or the chart would show a crash."""
    splits = {(stock.ticker, stock.split.day): stock.split.ratio
              for _, report in ordered for stock in report.stocks if stock.split}
    for (ticker, day), ratio in splits.items():
        closes = stocks[ticker]["values"]["last_close"] if ticker in stocks else []
        for index, close in enumerate(closes):
            if close is not None and ordered[index][1].prices_as_of < day:
                closes[index] = round(close / ratio, 6)


def dashboard_data(reports: list[tuple[str, WeeklyReport]]) -> dict:
    """``reports`` as (slug, report) pairs in any order -> the page's data, oldest week first.

    Each stock gets one list per measure, with ``None`` for weeks it was
    missing or had no value.
    """
    ordered = sorted(reports, key=lambda pair: pair[0])
    weeks = [slug for slug, _ in ordered]
    stocks: dict[str, dict] = {}
    for index, (_, report) in enumerate(ordered):
        for stock in report.stocks:
            if not stock.has_prices:
                continue
            series = stocks.setdefault(
                stock.ticker,
                {"currency": stock.currency, "values": {key: [None] * len(weeks) for key, _, _ in MEASURES}},
            )
            series["name"] = stock.name or series.get("name") or stock.ticker  # the newest week's
            for key, _, _ in MEASURES:
                value = _value(stock, key)
                series["values"][key][index] = None if value is None else round(float(value), 6)
    _in_new_shares(ordered, stocks)
    return {
        "weeks": weeks,
        "measures": [{"key": key, "label": label, "kind": kind} for key, label, kind in MEASURES],
        "stocks": {ticker: stocks[ticker] for ticker in sorted(stocks)},
    }
