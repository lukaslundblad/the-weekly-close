""""The week in two minutes": a few plain sentences at the top of the report.

Pure functions over performance numbers, so the wording is easy to test.
Performance values are fractions (0.02 == 2%), as from ``summarize_performance``.
Facts only: which way things moved, never what to buy or sell.
"""
from __future__ import annotations

from dataclasses import dataclass

from weekly_close.report.formatting import format_fraction

SECTION_TITLE = "The week in two minutes"


@dataclass(frozen=True)
class Move:
    """One index or stock: its name and its 1-week and 6-month change."""

    label: str
    one_week: float | None
    six_months: float | None = None


def _pct(value: float) -> str:
    return format_fraction(value, signed=True)


def _known(moves: list[Move], attribute: str) -> list[Move]:
    return [move for move in moves if getattr(move, attribute) is not None]


def _beat_sentence(count: int, total: int, index: str) -> str:
    """E.g. "1 of your 6 stocks did better than OMXS30 this week."."""
    if total == 1:
        verb = "did better" if count == 1 else "did not do better"
        return f"your stock {verb} than {index} this week."
    if count == total:
        who = f"all {total} of your stocks"
    elif count == 0:
        who = f"none of your {total} stocks"
    else:
        who = f"{count} of your {total} stocks"
    return f"{who} did better than {index} this week."


def cluster_buy_line(clusters: list[tuple[str, int]], window_days: int) -> str | None:
    """E.g. "**Insider cluster buys:** SWEC-B.ST (3 insiders) in the last 14 days."; None without any."""
    if not clusters:
        return None
    parts = ", ".join(f"{label} ({people} insiders)" for label, people in clusters)
    return f"**Insider cluster buys:** {parts} in the last {window_days} days."


def week_summary_lines(
    indexes: list[Move], stocks: list[Move], benchmark: str | None = None
) -> list[str]:
    """Summary sentences (with Markdown bold labels); empty when there is nothing to say.

    ``benchmark`` names the index in ``indexes`` that stocks are compared to
    (the Swedish index for a Swedish watchlist).
    """
    lines: list[str] = []

    markets = _known(indexes, "one_week")
    if markets:
        parts = ", ".join(f"{move.label} {_pct(move.one_week)}" for move in markets)
        lines.append(f"**Markets this week:** {parts}.")

    weekly = _known(stocks, "one_week")
    if weekly:
        risers = sum(1 for move in weekly if move.one_week > 0)
        average = sum(move.one_week for move in weekly) / len(weekly)
        noun = "stock" if len(weekly) == 1 else "stocks"
        lines.append(
            f"**Your watchlist:** {risers} of {len(weekly)} {noun} rose this week;"
            f" the average move was {_pct(average)}."
        )

    if len(weekly) >= 2:
        ranked = sorted(weekly, key=lambda move: move.one_week, reverse=True)
        best, worst = ranked[0], ranked[-1]
        lines.append(
            f"**Best and worst week:** {best.label} {_pct(best.one_week)},"
            f" {worst.label} {_pct(worst.one_week)}."
        )

    reference = next((m for m in markets if m.label == benchmark), None) if benchmark else None
    if reference is not None and weekly:
        beat = sum(1 for move in weekly if move.one_week > reference.one_week)
        lines.append(
            f"**Against {reference.label}:** {_beat_sentence(beat, len(weekly), reference.label)}"
        )

    half_year = _known(stocks, "six_months")
    if len(half_year) >= 2:
        ranked = sorted(half_year, key=lambda move: move.six_months, reverse=True)
        lines.append(
            f"**Over six months:** {ranked[0].label} leads at {_pct(ranked[0].six_months)};"
            f" {ranked[-1].label} trails at {_pct(ranked[-1].six_months)}."
        )

    missing = [move.label for move in stocks if move.one_week is None]
    if missing:
        lines.append(f"**No price data this week:** {', '.join(missing)}.")

    return lines
