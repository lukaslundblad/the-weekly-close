"""Weekly tips: which stocks on the list to buy and which to sell, by a fixed rule.

Each stock gets points: its average place in the list (0 = last, 1 = first)
over the parts of ``RULE``. The highest get a buy tip and the lowest a sell
tip, one in five of the list each way. The rule was chosen and tested in
``scripts/backtest_tips.py`` (docs/tips-test.md) and is the same every week, so
the running score says something about it. A changed rule needs a new
``RULE_VERSION``, which starts the score over.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

import pandas as pd

from weekly_close.report.formatting import format_fraction
from weekly_close.report.model import StockSnapshot, Tip, TipResult, TipsResult, WeeklyReport
from weekly_close.report.scorecard import MIN_PEERS, percentile_ranks, row_ranks, score_input

if TYPE_CHECKING:
    from weekly_close.history import WeekRecord

# The parts of the points: scorecard rows, and the two measures in ``_measure``. False: a low place is good.
RULE = {
    "Value": True, "Quality": True, "Momentum": True, "Sentiment": True, "Risk": False,
    "near_high": True, "dividend_yield": True,
}
RULE_VERSION = 1
# What the backtest found, for the reader (docs/tips-test.md); (weeks, buy, sell, buy right, sell right, by chance).
TEST = {
    "short": "In the backtest, tips like these were right about as often as a coin after one week.",
    "lines": [
        "We gave tips by the same rule to made-up lists of ten larger Swedish shares, every week from August 2016 to "
        "December 2026. **After one week the tips were no better than chance.**",
        "**After three months there was a small pattern**, most of all for the sell tips: those shares did 1.6 percentage "
        "points worse than their list. Nearly all of it came from 2022 onwards, so it may not last.",
        "Trading costs are not taken off. For a small share they are often larger than these differences.",
    ],
    "rows": [
        ("1 week", 0.0001, -0.0006, 0.504, 0.520, "50% / 51%"),
        ("4 weeks", 0.0013, -0.0050, 0.507, 0.541, "49% / 51%"),
        ("13 weeks", 0.0061, -0.0162, 0.515, 0.561, "49% / 52%"),
    ],
    "rule": "Each stock gets points for its place in your list on seven things: the five scores (Value, Quality, Momentum, "
            "Sentiment, and a low Risk), how near the price is to its 52-week high, and the dividend yield. They count "
            "the same. The one in five with the most points gets a buy tip, the one in five with the fewest a sell tip.",
}
MIN_STOCKS = 4
MAX_EACH_WAY = 3


def near_high(stock: StockSnapshot) -> float | None:
    """The last close over the 52-week high: 1.0 is at the high."""
    high = stock.metrics.fifty_two_week_high
    if not high or not stock.last_close or high <= 0:
        return None
    return min(1.0, stock.last_close / high)


def _measure(stock: StockSnapshot, key: str) -> float | None:
    return near_high(stock) if key == "near_high" else stock.metrics.dividend_yield


def part_ranks(stocks: list[StockSnapshot], rule: Mapping[str, bool] = RULE, insiders_known: bool = True) -> dict[str, dict[str, float]]:
    """Per stock with prices: its place on each part of the rule, 1.0 the best."""
    rows = row_ranks(stocks, insiders_known)
    places: dict[str, dict[str, float]] = {stock.ticker: {} for stock in stocks if stock.has_prices}
    for part, high_is_good in rule.items():
        ranks = rows.get(part)
        if ranks is None:
            values = {s.ticker: value for s in stocks if s.has_prices and (value := _measure(s, part)) is not None}
            ranks = percentile_ranks(values) if len(values) >= MIN_PEERS else {}
        for ticker, rank in ranks.items():
            places[ticker][part] = rank if high_is_good else 1 - rank
    return places


def points(places: dict[str, dict[str, float]], rule: Mapping[str, bool] = RULE) -> dict[str, float]:
    """The average place; a stock with fewer than half of the parts gets none."""
    return {ticker: sum(own.values()) / len(own) for ticker, own in places.items() if own and len(own) * 2 >= len(rule)}


def choose(scored: dict[str, float]) -> tuple[list[str], list[str]]:
    """The tickers to buy (best first) and to sell (worst first)."""
    if len(scored) < MIN_STOCKS:
        return [], []
    each_way = min(MAX_EACH_WAY, max(1, round(len(scored) / 5)))
    ordered = sorted(scored, key=lambda ticker: (-scored[ticker], ticker))
    return ordered[:each_way], ordered[::-1][:each_way]


def _whole(value: float, signed: bool = False) -> str:
    """A percentage without decimals: enough for a reason."""
    return f"{value * 100:{'+' if signed else ''}.0f}%"


def reason(stock: StockSnapshot, part: str, good: bool) -> str:
    """One part of the points in words, with the stock's own number where there is one."""
    m = stock.metrics
    if part == "Value":
        numbers = [f"{label} {value:.1f}" for label, value in (
            ("P/E", score_input(stock, "metrics.pe_ratio")), ("EV/EBIT", score_input(stock, "metrics.ev_to_ebit"))) if value]
        words = "low price for its profit" if good else "high price for its profit"
    elif part == "Quality":
        numbers = [f"operating margin {_whole(m.operating_margin)}"] if m.operating_margin is not None else []
        words = "earns well" if good else "earns less than the others"
    elif part == "Momentum":
        numbers = [f"{_whole(m.momentum_12_1, True)} in a year, not counting the last month"] if m.momentum_12_1 is not None else []
        words = "strong price trend" if good else "weak price trend"
    elif part == "Sentiment":
        buying = stock.insider_buying.people if stock.insider_buying else 0
        short = stock.short_interest.percent if stock.short_interest else None
        numbers = [f"{buying} {'insider' if buying == 1 else 'insiders'} bought"] if buying and good else []
        if short and not good:
            numbers = [f"{short * 100:.1f}% of the shares sold short"]
        words = "insiders and short sellers point up" if good else "insiders and short sellers point down"
    elif part == "Risk":
        numbers = [f"volatility {_whole(m.volatility)}"] if m.volatility is not None else []
        words = "calm share" if good else "swings a lot"
    elif part == "near_high":
        below = 1 - (near_high(stock) or 0)
        words, numbers = ("near its 52-week high" if good else "far below its 52-week high"), [f"{_whole(below)} below"] if below >= 0.005 else ["right at it"]
    else:
        words = "high dividend" if good else "small or no dividend"
        numbers = [f"{m.dividend_yield * 100:.1f}% a year"] if m.dividend_yield else []
    return words + (f" ({', '.join(numbers)})" if numbers else "")


REASONS = 2


def make_tips(stocks: list[StockSnapshot], insiders_known: bool = True) -> list[Tip]:
    """The week's tips, buys first; none for a list too short to choose from."""
    places = part_ranks(stocks, insiders_known=insiders_known)
    by_ticker = {stock.ticker: stock for stock in stocks}
    tips = []
    for call, tickers in zip(("buy", "sell"), choose(points(places)), strict=True):
        for ticker in tickers:
            stock, good = by_ticker[ticker], call == "buy"
            # What moved it most: the parts furthest up (or down) the list, on that side of the middle.
            parts = sorted(places[ticker].items(), key=lambda part: part[1], reverse=good)
            telling = [part for part, place in parts if (place > 0.5 if good else place < 0.5)][:REASONS]
            tips.append(Tip(
                ticker=ticker, call=call, name=stock.name, price=stock.last_close, currency=stock.currency,
                reasons=[reason(stock, part, good) for part in telling],
            ))
    return tips


def apply_tips(report: WeeklyReport) -> None:
    report.tips = make_tips(report.stocks, insiders_known=not report.insiders_failed)
    report.tips_rule = RULE_VERSION if report.tips else 0


def change_since(history, day: str) -> float | None:
    """The change from the first close after ``day`` (ISO) to the newest one; None with fewer than two since.

    The tips come out when the exchanges are closed, so that is the first close a reader could buy at.
    Prices are adjusted for splits and dividends, so it is what an owner got.
    """
    if history is None or "Close" not in history.columns or not isinstance(history.index, pd.DatetimeIndex):
        return None
    closes = history["Close"].dropna()
    later = closes[[when.date().isoformat() > day for when in closes.index]]
    return float(later.iloc[-1] / later.iloc[0] - 1) if len(later) > 1 else None


def score_tips(before: WeekRecord, changes: Mapping[str, float | None], until: str,
               index_change: float | None = None) -> TipsResult | None:
    """How an earlier week's tips did, against the average of its whole list; None when nothing can be compared."""
    known = [change for ticker in before.stocks if (change := changes.get(ticker)) is not None]
    if not before.tips or len(known) < MIN_STOCKS:
        return None
    average = sum(known) / len(known)
    results = []
    for tip in before.tips:
        change = changes.get(tip.ticker)
        right = None if change is None else change > average if tip.call == "buy" else change < average
        results.append(TipResult(ticker=tip.ticker, call=tip.call, name=tip.name, change=change, right=right))
    return TipsResult(
        week=before.week, week_year=before.week_year, rule=before.tips_rule, since=before.prices_as_of, until=until,
        tips=results, list_change=average, index_change=index_change,
    )


def reasons_text(tip: Tip) -> str:
    text = ", ".join(tip.reasons) or "its place in the list, no single number stands out"
    return text[0].upper() + text[1:] + "."


def _moved(value: float) -> str:
    if round(value, 4) == 0:
        return "stood still"
    return f"{'rose' if value > 0 else 'fell'} {format_fraction(abs(value))}"


def result_line(result: TipsResult) -> str:
    """How the earlier tips did, in two sentences."""
    buy, sell = result.average("buy"), result.average("sell")
    parts = [f"the {call} tips {_moved(value)}" for call, value in (("buy", buy), ("sell", sell)) if value is not None]
    if not parts:
        return f"No prices to score the tips from week {result.week} with."
    text = " and ".join(parts)
    text = text[0].upper() + text[1:]
    if result.list_change is not None:
        text += f" on average, while the whole list {_moved(result.list_change)}"
        if result.index_change is not None:
            text += f" and OMXS30 {_moved(result.index_change)}"
    known = [tip.right for tip in result.tips if tip.right is not None]
    return f"{text}. {sum(known)} of {len(known)} tips from week {result.week} were right."
