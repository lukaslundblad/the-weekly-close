"""World-markets overview: major indices, currencies, commodities and rates.

One table at the top of the report, with the last close, the 1-day and
1-week change, and a flag on moves that are large *for that market*: a move
is flagged when it is more than `LARGE_MOVE_THRESHOLD` times the market's
typical move over the last six months (its standard deviation). A 2% day is
ordinary for oil and rare for the S&P 500.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Literal

import yfinance as yf

from weekly_close import run_summary

log = logging.getLogger(__name__)

ChangeKind = Literal["percent", "points"]


@dataclass(frozen=True)
class Market:
    name: str
    symbol: str
    # "percent": changes in percent of the price. "points": the value is itself a
    # percentage (a bond yield), so changes are shown in basis points.
    change: ChangeKind = "percent"
    unit: str = ""


WORLD_MARKETS: tuple[Market, ...] = (
    Market("OMX Stockholm 30", "^OMX"),
    Market("STOXX Europe 600", "^STOXX"),
    Market("DAX (Germany)", "^GDAXI"),
    Market("FTSE 100 (UK)", "^FTSE"),
    Market("S&P 500 (US)", "^GSPC"),
    Market("Nasdaq Composite (US)", "^IXIC"),
    Market("Nikkei 225 (Japan)", "^N225"),
    Market("Hang Seng (Hong Kong)", "^HSI"),
    Market("USD/SEK", "SEK=X"),
    Market("EUR/SEK", "EURSEK=X"),
    Market("Brent crude", "BZ=F", unit="USD"),
    Market("Gold", "GC=F", unit="USD"),
    Market("US 10-year yield", "^TNX", change="points", unit="%"),
    Market("VIX (US volatility)", "^VIX"),
)

LARGE_MOVE_THRESHOLD = 2.5
TRADING_DAYS_PER_WEEK = 5
# Fewer daily changes than this and "typical" means little: no flag.
_MIN_HISTORY = 40


@dataclass(frozen=True)
class MarketMove:
    market: Market
    last: float
    as_of: str
    day: float | None
    week: float | None
    # Size of the move relative to the market's typical move (1.0 = typical).
    day_ratio: float | None
    week_ratio: float | None


def fetch_world_closes(markets: tuple[Market, ...] = WORLD_MARKETS, period: str = "6mo") -> dict:
    """Daily closes per symbol (a pandas Series each), in one batch request.

    Returns an empty dict when the download fails; symbols without data are
    left out.
    """
    symbols = [market.symbol for market in markets]
    try:
        data = yf.download(
            symbols, period=period, interval="1d", progress=False, threads=True, auto_adjust=True
        )
        closes = data["Close"]
    except Exception as exc:
        log.warning("world markets download failed: %r", exc)
        return {}
    result = {}
    for symbol in symbols:
        if symbol in getattr(closes, "columns", ()):
            series = closes[symbol].dropna()
            if len(series) >= 2:
                result[symbol] = series
    return result


def _change(closes, lookback: int, kind: ChangeKind) -> float | None:
    if len(closes) <= lookback:
        return None
    start, end = float(closes.iloc[-1 - lookback]), float(closes.iloc[-1])
    if kind == "points":
        return end - start
    return (end - start) / start if start else None


def _typical_move(closes, horizon: int, kind: ChangeKind) -> float | None:
    """Standard deviation of past daily changes, scaled to `horizon` days.

    The latest day is excluded, so a big move does not raise its own bar.
    """
    history = closes.iloc[:-1]
    if len(history) < _MIN_HISTORY:
        return None
    daily = history.diff() if kind == "points" else history.pct_change()
    std = float(daily.dropna().std())
    if not std or math.isnan(std):
        return None
    return std * math.sqrt(horizon)


def _ratio(change: float | None, typical: float | None) -> float | None:
    if change is None or typical is None:
        return None
    return abs(change) / typical


def summarize_market(market: Market, closes) -> MarketMove:
    day = _change(closes, 1, market.change)
    week = _change(closes, TRADING_DAYS_PER_WEEK, market.change)
    return MarketMove(
        market=market,
        last=float(closes.iloc[-1]),
        as_of=closes.index[-1].date().isoformat(),
        day=day,
        week=week,
        day_ratio=_ratio(day, _typical_move(closes, 1, market.change)),
        week_ratio=_ratio(week, _typical_move(closes, TRADING_DAYS_PER_WEEK, market.change)),
    )


def _format_change(value: float | None, kind: ChangeKind) -> str:
    if value is None:
        return "N/A"
    if kind == "points":
        return f"{value * 100:+.0f} bp"
    return f"{value * 100:+.2f}%"


def _format_last(move: MarketMove) -> str:
    unit = move.market.unit
    if unit == "%":
        return f"{move.last:.2f}%"
    text = f"{move.last:,.2f}"
    return f"{text} {unit}" if unit else text


def _flag(move: MarketMove) -> str:
    flags = []
    if move.day_ratio is not None and move.day_ratio >= LARGE_MOVE_THRESHOLD:
        flags.append(f"large 1-day move ({move.day_ratio:.1f}x typical)")
    if move.week_ratio is not None and move.week_ratio >= LARGE_MOVE_THRESHOLD:
        flags.append(f"large 1-week move ({move.week_ratio:.1f}x typical)")
    return "**" + "; ".join(flags).capitalize() + "**" if flags else ""


def biggest_weekly_moves(moves: list[MarketMove], count: int = 3) -> list[MarketMove]:
    """The moves that stand out most against each market's own volatility."""
    ranked = [move for move in moves if move.week_ratio is not None]
    ranked.sort(key=lambda move: move.week_ratio, reverse=True)
    return ranked[:count]


def build_world_section(closes_by_symbol: dict, markets: tuple[Market, ...] = WORLD_MARKETS) -> str:
    """Markdown for the world-markets section."""
    moves = [
        summarize_market(market, closes_by_symbol[market.symbol])
        for market in markets
        if market.symbol in closes_by_symbol
    ]
    lines = ["## World markets", ""]
    if not moves:
        lines.append("World market data is unavailable for this report.")
        return "\n".join(lines)

    standouts = biggest_weekly_moves(moves)
    if standouts:
        summary = ", ".join(
            f"{move.market.name} {_format_change(move.week, move.market.change)}" for move in standouts
        )
        lines.append(f"Biggest moves this week, relative to each market's usual swings: {summary}.")
        lines.append("")

    lines.append("| Market | Last close | 1 day | 1 week | Note |")
    lines.append("| --- | ---: | ---: | ---: | --- |")
    for move in moves:
        lines.append(
            f"| {move.market.name} | {_format_last(move)} | "
            f"{_format_change(move.day, move.market.change)} | "
            f"{_format_change(move.week, move.market.change)} | {_flag(move)} |"
        )
    missing = [market.name for market in markets if market.symbol not in closes_by_symbol]
    lines.append("")
    note = (
        f"*Last close per market (dates differ by time zone). Flagged: moves over "
        f"{LARGE_MOVE_THRESHOLD:g} times the market's typical move over six months.*"
    )
    if missing:
        note += f" *No data: {', '.join(missing)}.*"
    lines.append(note)
    return "\n".join(lines)


def build_world_markets_section() -> str:
    """Fetch and build the section; never raises, so the report always completes."""
    try:
        return build_world_section(fetch_world_closes())
    except Exception as exc:
        log.warning("world markets section failed: %r", exc)
        run_summary.section_failed("world markets")
        return "## World markets\n\nWorld market data is unavailable for this report."
