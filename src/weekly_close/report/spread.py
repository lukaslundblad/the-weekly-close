"""How well a few positions balance each other: the largest one, the swings of them all together, and the pair
that moves most alike. Pure functions over the daily closes a report already holds.

Everything is counted within one currency, since the report has no exchange rates to add currencies up with.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from weekly_close.report.risk import TRADING_DAYS_PER_YEAR

MIN_DAYS = 60  # fewer common trading days say little about how shares move together
# Above this correlation two shares are said to move much alike; the usual pair on one exchange is around 0.3.
ALIKE = 0.5


@dataclass
class Spread:
    currency: str | None
    largest: str
    largest_share: float  # of the value, a fraction
    swing: float | None = None  # all positions together, yearly rate
    single_swing: float | None = None  # the positions one by one, weighted by value
    worst_fall: float | None = None  # a negative fraction, over the same six months
    pair: tuple[str, str] | None = None  # the two that move most alike
    pair_correlation: float | None = None


def spread_from(values: Mapping[str, float], closes: Mapping[str, pd.Series], currency: str | None) -> Spread | None:
    """The spread of positions worth ``values``; None for fewer than two."""
    total = sum(values.values())
    if len(values) < 2 or total <= 0:
        return None
    largest = max(values, key=lambda name: values[name])
    result = Spread(currency, largest, values[largest] / total)
    if any(name not in closes or closes[name].empty for name in values):
        return result  # a number for some of the positions would look like one for all
    table = pd.DataFrame({name: closes[name] for name in values}).dropna()
    if len(table) < MIN_DAYS:
        return result
    weights = pd.Series(values) / total
    # The shares owned today, held through the period: what these positions have been worth.
    worth = (table / table.iloc[-1] * weights).sum(axis=1)
    daily = table.pct_change().dropna()
    yearly = math.sqrt(TRADING_DAYS_PER_YEAR)
    result.swing = float(worth.pct_change().dropna().std()) * yearly
    result.single_swing = float((daily.std() * weights).sum()) * yearly
    result.worst_fall = float((worth / worth.cummax() - 1).min())
    alike = daily.corr()
    pairs = [(alike.loc[a, b], a, b) for i, a in enumerate(table) for b in list(table)[i + 1:]]
    pairs = [pair for pair in pairs if pair[0] == pair[0]]  # a price that never moved has no correlation
    if pairs:
        correlation, first, second = max(pairs)
        result.pair, result.pair_correlation = (first, second), float(correlation)
    return result


def _pct(value: float) -> str:
    return f"{abs(value) * 100:.0f}%"


def spread_lines(spread: Spread) -> list[str]:
    """The spread in plain sentences. Facts only."""
    lines = [f"{spread.largest} is the largest: {_pct(spread.largest_share)} of the value in {spread.currency or 'this currency'}."]
    if spread.swing is not None and spread.single_swing is not None and spread.worst_fall is not None:
        why = "when some fall, others don't" if spread.swing < 0.9 * spread.single_swing else "they mostly rise and fall together"
        lines.append(
            f"Together they swing about {_pct(spread.swing)} a year, against {_pct(spread.single_swing)} one by one: "
            f"{why}. At its worst in the last six months, "
            f"what you own today was worth {_pct(spread.worst_fall)} less than at an earlier high."
        )
    if spread.pair and spread.pair_correlation is not None:
        first, second = spread.pair
        if spread.pair_correlation >= ALIKE:
            lines.append(f"{first} and {second} move much alike, so owning both spreads the risk less than it seems.")
        else:
            lines.append("No two of them move much alike.")
    return lines
