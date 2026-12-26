"""The scorecard and "Signals this week": what a stock card leads with.

**Scorecard.** Five rows, each a score from 1 to 5 that says where a stock
ranks *within the watchlist* (not against the market):

- Value: cheaper on EV/EBIT and P/E scores higher.
- Quality: higher gross profit to assets, ROIC and operating margin.
- Momentum: stronger 12-1 month momentum and 6-month change.
- Sentiment: more insiders buying, less short interest and a falling one.
- Risk: higher volatility and a deeper fall from a high (5 = bumpiest).

Each input is turned into a percentile rank among the stocks that have it
(0 = lowest, 1 = highest, after flipping "lower is better" inputs); a row is
the mean of its inputs' ranks, bucketed into five equal bands. A row needs at
least ``MIN_PEERS`` stocks with data, so a one-stock watchlist gets no scores.

**Signals.** Events only, in plain sentences: insider purchases, a short
interest move, an unusually large weekly move, a new 52-week high or low, a
financial report published this week. A quiet week has none. Facts only,
never a call to buy or sell.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

from weekly_close.report.formatting import format_compact
from weekly_close.report.model import Score, StockSnapshot
from weekly_close.report.splits import split_text
from weekly_close.sectors import classify

# (attribute path, higher_is_more): the inputs of each row. ``higher_is_more``
# False flips the input, e.g. a low EV/EBIT means *more* value.
ROWS: dict[str, list[tuple[str, bool]]] = {
    "Value": [("metrics.ev_to_ebit", False), ("metrics.pe_ratio", False)],
    "Quality": [
        ("metrics.gross_profit_to_assets", True),
        ("metrics.roic", True),
        ("metrics.operating_margin", True),
    ],
    "Momentum": [("metrics.momentum_12_1", True), ("performance.six_months", True)],
    "Sentiment": [("insider_buyers", True), ("short_percent", False), ("short_change", False)],
    "Risk": [("metrics.volatility", True), ("drawdown_depth", True)],
}
ROW_NAMES = tuple(ROWS)
MIN_PEERS = 3

# Valuation ratios at or below zero (losses) can't be ranked as "cheap".
_POSITIVE_ONLY = {"metrics.ev_to_ebit", "metrics.pe_ratio"}


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def score_input(stock: StockSnapshot, path: str) -> float | None:
    """The number a row ranks a stock by; None when it is missing or can't be ranked."""
    if path == "insider_buyers":
        # Only stocks matched in FI's register (short interest known) have a meaningful 0.
        if stock.insider_buying is not None:
            return float(stock.insider_buying.people)
        return 0.0 if stock.short_interest is not None else None
    if path == "short_percent":
        if stock.short_interest is None:
            return None
        # No reported position means below 0.1%: count it as zero.
        return stock.short_interest.percent or 0.0
    if path == "short_change":
        return stock.short_interest.change if stock.short_interest else None
    if path == "drawdown_depth":
        drawdown = _number(stock.metrics.max_drawdown)
        return None if drawdown is None else abs(drawdown)
    if path == "metrics.pe_ratio" and classify(stock.ticker, None, None) == "investment":
        return None  # their profit is mostly the year's change in what the holdings are worth
    owner, _, name = path.partition(".")
    value = _number(getattr(getattr(stock, owner), name, None))
    if value is not None and path in _POSITIVE_ONLY and value <= 0:
        return None
    return value


def percentile_ranks(values: dict[str, float]) -> dict[str, float]:
    """0.0 for the lowest value, 1.0 for the highest; ties share their average rank."""
    if len(values) < 2:
        return {}
    ordered = sorted(values.values())
    last = len(ordered) - 1
    ranks = {}
    for key, value in values.items():
        first = ordered.index(value)
        count = ordered.count(value)
        ranks[key] = (first + (count - 1) / 2) / last
    return ranks


def band(rank: float) -> int:
    """A 0..1 rank as a score from 1 to 5 in equal bands."""
    return min(5, 1 + int(rank * 5))


def row_ranks(stocks: list[StockSnapshot], insiders_known: bool = True) -> dict[str, dict[str, float]]:
    """Per row: each priced stock's place in the list, 0.0 to 1.0, the mean of its inputs' ranks.

    ``insiders_known=False`` (the register did not answer) leaves insider
    buying out, instead of ranking every stock as having none.
    """
    priced = [stock for stock in stocks if stock.has_prices]
    rows: dict[str, dict[str, float]] = {}
    for name, inputs in ROWS.items():
        found: dict[str, list[float]] = {}
        for path, higher_is_more in inputs:
            if path == "insider_buyers" and not insiders_known:
                continue
            values = {stock.ticker: score_input(stock, path) for stock in priced}
            values = {ticker: value for ticker, value in values.items() if value is not None}
            if len(values) < MIN_PEERS:
                continue
            for ticker, rank in percentile_ranks(values).items():
                found.setdefault(ticker, []).append(rank if higher_is_more else 1 - rank)
        rows[name] = {ticker: sum(ranks) / len(ranks) for ticker, ranks in found.items()}
    return rows


def scorecards(stocks: list[StockSnapshot], insiders_known: bool = True) -> dict[str, list[Score]]:
    """Each stock's five rows, by ticker. Stocks without prices get none."""
    rows = row_ranks(stocks, insiders_known)
    return {
        stock.ticker: [
            Score(name=name, value=band(rank) if (rank := rows[name].get(stock.ticker)) is not None else None)
            for name in ROWS
        ]
        for stock in stocks
        if stock.has_prices
    }


def apply_scorecards(stocks: list[StockSnapshot], insiders_known: bool = True) -> None:
    """Fill every priced stock's ``scorecard`` in place."""
    cards = scorecards(stocks, insiders_known)
    for stock in stocks:
        card = cards.get(stock.ticker, [])
        # A card with no ranked row (too few stocks with data) is left out.
        stock.scorecard = card if any(score.value is not None for score in card) else []


# A weekly move this many times the stock's usual weekly move is a signal.
UNUSUAL_MOVE_RATIO = 2.0
# A short interest move of at least this many percentage points is a signal.
SHORT_CHANGE_SIGNAL = 0.003
# Within this share of the 52-week high or low counts as "at" it.
AT_EXTREME = 0.005
# A financial report published less than this many days before the price date; one from the Friday before was
# in the last edition.
REPORT_DAYS = 7
# And a share split this recent is news.
SPLIT_DAYS = 7


def _day(value: str) -> str:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return value
    return f"{day.day} {day.strftime('%b')}"


def stock_signals(stock: StockSnapshot, prices_as_of: str) -> list[str]:
    """This week's events for one stock, most telling first."""
    if not stock.has_prices:
        return []
    signals = []
    if stock.split is not None and (
        date.fromisoformat(prices_as_of) - date.fromisoformat(stock.split.day) < timedelta(days=SPLIT_DAYS)
    ):
        signals.append(split_text(stock.split))
    buying = stock.insider_buying
    if buying is not None and buying.purchases and buying.is_new:
        latest = buying.purchases[0]
        who = f"{latest.role} {latest.person}".strip() if latest.role else latest.person
        amount = f" {format_compact(latest.value, latest.currency)} of" if latest.value is not None else ""
        signals.append(f"Insider purchase: {who} bought{amount} shares on {_day(latest.day)}.")
        if buying.cluster:
            signals.append(f"Cluster buy: {buying.people} insiders bought in the last {buying.window_days} days.")

    short = stock.short_interest
    if short is not None and short.change is not None and abs(short.change) >= SHORT_CHANGE_SIGNAL:
        now = short.percent or 0.0
        before = now - short.change
        verb = "rose" if short.change > 0 else "fell"
        signals.append(f"Short interest {verb} from {before * 100:.1f}% to {now * 100:.1f}%.")

    week = _number(stock.performance.one_week)
    volatility = _number(stock.metrics.volatility)
    if week is not None and volatility:
        usual = volatility / math.sqrt(52)
        if usual > 0 and abs(week) >= UNUSUAL_MOVE_RATIO * usual:
            verb = "Rose" if week > 0 else "Fell"
            signals.append(
                f"{verb} {abs(week) * 100:.1f}% this week, {abs(week) / usual:.1f} times its usual weekly move."
            )

    close = _number(stock.last_close)
    high, low = _number(stock.metrics.fifty_two_week_high), _number(stock.metrics.fifty_two_week_low)
    if close is not None and high and close >= high * (1 - AT_EXTREME):
        signals.append("At a 52-week high.")
    elif close is not None and low and close <= low * (1 + AT_EXTREME):
        signals.append("At a 52-week low.")

    if stock.results:
        signals.append(stock.results)
        return signals
    as_of = date.fromisoformat(prices_as_of)
    for release in stock.press_releases:
        try:
            recent = as_of - date.fromisoformat(release.day) < timedelta(days=REPORT_DAYS)
        except ValueError:
            continue
        if release.financial_report and recent:
            signals.append(f"Financial report published on {_day(release.day)}: {release.title}.")
            break
    return signals


def apply_signals(stocks: list[StockSnapshot], prices_as_of: str) -> None:
    for stock in stocks:
        stock.signals = stock_signals(stock, prices_as_of)
