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
from weekly_close.market_data import close_a_week_before
from weekly_close.report.formatting import drop_zero_sign
from weekly_close.report.model import WorldMarkets, WorldMove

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
    return _difference(float(closes.iloc[-1 - lookback]), float(closes.iloc[-1]), kind)


def _difference(start: float | None, end: float, kind: ChangeKind) -> float | None:
    if start is None:
        return None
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
    week_start = close_a_week_before(closes) if len(closes) > TRADING_DAYS_PER_WEEK else None
    week = _difference(week_start, float(closes.iloc[-1]), market.change)
    return MarketMove(
        market=market,
        last=float(closes.iloc[-1]),
        as_of=closes.index[-1].date().isoformat(),
        day=day,
        week=week,
        day_ratio=_ratio(day, _typical_move(closes, 1, market.change)),
        week_ratio=_ratio(week, _typical_move(closes, TRADING_DAYS_PER_WEEK, market.change)),
    )


def format_world_change(value: float | None, kind: str) -> str:
    if value is None:
        return "N/A"
    if kind == "points":
        return drop_zero_sign(f"{value * 100:+.0f} bp")
    return drop_zero_sign(f"{value * 100:+.2f}%")


def format_world_last(move: WorldMove) -> str:
    if move.unit == "%":
        return f"{move.last:.2f}%"
    text = f"{move.last:,.2f}"
    return f"{text} {move.unit}" if move.unit else text


def world_flag(move: WorldMove, threshold: float = LARGE_MOVE_THRESHOLD) -> str:
    """E.g. "Large 1-day move (3.1x typical)"; empty when the move is ordinary."""
    flags = []
    if move.day_ratio is not None and move.day_ratio >= threshold:
        flags.append(f"large 1-day move ({move.day_ratio:.1f}x typical)")
    if move.week_ratio is not None and move.week_ratio >= threshold:
        flags.append(f"large 1-week move ({move.week_ratio:.1f}x typical)")
    return "; ".join(flags).capitalize()


def biggest_weekly_moves(moves: list[MarketMove], count: int = 3) -> list[MarketMove]:
    """The moves that stand out most against each market's own volatility."""
    ranked = [move for move in moves if move.week_ratio is not None]
    ranked.sort(key=lambda move: move.week_ratio, reverse=True)
    return ranked[:count]


def world_snapshot(closes_by_symbol: dict, markets: tuple[Market, ...] | None = None) -> WorldMarkets:
    """The world-markets data for the report, from daily closes per symbol."""
    markets = WORLD_MARKETS if markets is None else markets
    moves = [
        summarize_market(market, closes_by_symbol[market.symbol])
        for market in markets
        if market.symbol in closes_by_symbol
    ]
    return WorldMarkets(
        moves=[
            WorldMove(
                name=move.market.name,
                symbol=move.market.symbol,
                change_kind=move.market.change,
                unit=move.market.unit,
                last=move.last,
                day=move.day,
                week=move.week,
                day_ratio=move.day_ratio,
                week_ratio=move.week_ratio,
            )
            for move in moves
        ],
        standouts=[move.market.symbol for move in biggest_weekly_moves(moves)],
        missing=[market.name for market in markets if market.symbol not in closes_by_symbol],
        threshold=LARGE_MOVE_THRESHOLD,
    )


def fetch_world_markets() -> WorldMarkets:
    """Fetch and summarise; never raises, so the report always completes."""
    try:
        return world_snapshot(fetch_world_closes())
    except Exception as exc:
        log.warning("world markets section failed: %r", exc)
        run_summary.section_failed("world markets")
        return WorldMarkets(failed=True)
