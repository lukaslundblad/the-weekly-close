"""Price context: where a stock trades in its 52-week range, and unusual volume.

Pure functions over numbers, so the wording is easy to test. Facts only,
never a call to buy or sell.
"""
from __future__ import annotations

import math

# This week's average daily volume must be at least this multiple of the
# usual level (or at most its inverse) to be worth a line.
UNUSUAL_VOLUME_RATIO = 1.5
WEEK_DAYS = 5
# Trading days before this week that define "usual" volume (about three months).
BASELINE_DAYS = 60
# Within this share of the range from either end counts as "near" it.
NEAR_EDGE = 0.10


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def range_position(close, low, high) -> float | None:
    """0.0 at the 52-week low, 1.0 at the high; ``None`` if unknown."""
    close, low, high = _number(close), _number(low), _number(high)
    if close is None or low is None or high is None or high <= low:
        return None
    return min(max((close - low) / (high - low), 0.0), 1.0)


def range_sentence(close, low, high) -> str | None:
    """E.g. "18% below the 52-week high, near the low of the range"."""
    position = range_position(close, low, high)
    if position is None:
        return None
    close, high = float(close), float(high)
    below_high = (high - close) / high if high else 0.0
    if below_high <= 0.005:
        text = "at its 52-week high"
    else:
        text = f"{below_high * 100:.0f}% below its 52-week high"
    if position <= NEAR_EDGE:
        text += ", near the low of the range"
    elif position >= 1 - NEAR_EDGE and below_high > 0.005:
        text += ", near the top of the range"
    return text


def volume_ratio(volumes) -> float | None:
    """This week's average daily volume divided by the usual level before it."""
    values = [v for v in (_number(x) for x in volumes) if v is not None]
    if len(values) < WEEK_DAYS + 20:
        return None
    week = values[-WEEK_DAYS:]
    baseline = values[-(WEEK_DAYS + BASELINE_DAYS):-WEEK_DAYS]
    usual = sum(baseline) / len(baseline)
    if usual <= 0:
        return None
    return (sum(week) / len(week)) / usual


def volume_sentence(volumes) -> str | None:
    """A sentence only when this week's volume was unusual."""
    ratio = volume_ratio(volumes)
    if ratio is None:
        return None
    if ratio >= UNUSUAL_VOLUME_RATIO:
        return f"Trading volume this week was {ratio:.1f}x its usual level."
    if ratio <= 1 / UNUSUAL_VOLUME_RATIO:
        return f"Trading volume this week was unusually low, {ratio * 100:.0f}% of its usual level."
    return None


def price_context_lines(history, metrics: dict) -> list[str]:
    """Markdown lines for a stock section; empty when nothing can be said."""
    lines: list[str] = []
    try:
        close = history["Close"].dropna().iloc[-1]
    except (KeyError, IndexError, TypeError, AttributeError):
        close = None
    sentence = range_sentence(close, metrics.get("fifty_two_week_low"), metrics.get("fifty_two_week_high"))
    if sentence:
        lines.append(f"- The price is {sentence}.")
    try:
        volumes = list(history["Volume"])
    except (KeyError, TypeError):
        volumes = []
    sentence = volume_sentence(volumes)
    if sentence:
        lines.append(f"- {sentence}")
    return lines
