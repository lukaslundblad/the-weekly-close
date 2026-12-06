"""Thesis tracker: one line per stock in the watchlist, checked every week.

A watchlist line can end with a thesis and a rule to watch, after a ``|``::

    BRAV.ST   Bravida Holding AB | thesis: margin recovery; watch: operating_margin > 6%

The rule names a metric, a comparison and a number; several conditions can be
joined with ``and``. Percentages may be written with ``%`` (``6%`` is 0.06),
the same fractions the report uses. Every week the report says whether the
rule holds, is broken, or can't be checked because a number is missing.

Personal and educational: the report checks the user's own rule, it never
says to buy or sell.
"""
from __future__ import annotations

import operator
import re
from dataclasses import dataclass

from weekly_close.report.model import StockSnapshot, Thesis, ThesisCheck

# Short names a rule may use, and the metric each one means.
ALIASES = {
    "pe": "pe_ratio",
    "p/e": "pe_ratio",
    "forward_pe": "forward_pe",
    "ev/ebit": "ev_to_ebit",
    "ev_ebit": "ev_to_ebit",
    "margin": "operating_margin",
    "momentum": "momentum_12_1",
    "gross_profitability": "gross_profit_to_assets",
    "yield": "dividend_yield",
    "drawdown": "max_drawdown",
    "short": "short_interest",
    "price": "last_close",
    "close": "last_close",
    "week": "one_week",
}

# Metrics that are fractions, shown as percentages.
PERCENT_METRICS = {
    "dividend_yield", "volatility", "max_drawdown", "momentum_12_1", "gross_profit_to_assets", "roic",
    "operating_margin", "operating_margin_change", "short_interest", "one_week", "six_months", "today",
}

# Plain-language names for the check lines.
LABELS = {
    "pe_ratio": "P/E", "forward_pe": "forward P/E", "peg_ratio": "PEG ratio", "eps": "EPS",
    "dividend_yield": "dividend yield", "market_cap": "market cap", "beta": "beta",
    "ev_to_ebit": "EV/EBIT", "gross_profit_to_assets": "gross profit to assets", "roic": "ROIC",
    "operating_margin": "operating margin", "operating_margin_change": "operating margin change",
    "momentum_12_1": "12-1 month momentum", "volatility": "volatility", "max_drawdown": "largest fall",
    "short_interest": "short interest", "last_close": "last close", "one_week": "1-week change",
    "six_months": "6-month change", "today": "today's change",
}

_OPERATORS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt}
_CONDITION_RE = re.compile(r"^\s*([A-Za-z_/0-9-]+?)\s*(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)\s*(%?)\s*$")


@dataclass(frozen=True)
class Condition:
    metric: str  # a key of LABELS
    op: str
    threshold: float  # a fraction for percentage metrics


def parse_annotation(text: str) -> tuple[str | None, str | None]:
    """``thesis: ...; watch: ...`` -> (thesis, watch). Unknown keys are ignored."""
    thesis = watch = None
    for part in text.split(";"):
        key, sep, value = part.partition(":")
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if key == "thesis" and value:
            thesis = value
        elif key == "watch" and value:
            watch = value
    return thesis, watch


def parse_watch(rule: str) -> list[Condition] | None:
    """The rule's conditions, or None when any part of it can't be read."""
    conditions = []
    for part in re.split(r"\s+and\s+", rule.strip(), flags=re.IGNORECASE):
        match = _CONDITION_RE.match(part)
        if not match:
            return None
        name, op, number, percent = match.groups()
        metric = ALIASES.get(name.lower(), name.lower())
        if metric not in LABELS:
            return None
        threshold = float(number)
        if percent:
            threshold /= 100
        conditions.append(Condition(metric, op, threshold))
    return conditions or None


def metric_value(stock: StockSnapshot, metric: str) -> float | None:
    if metric == "last_close":
        return stock.last_close
    if metric in ("today", "one_week", "six_months"):
        return getattr(stock.performance, metric)
    if metric == "short_interest":
        if stock.short_interest is None:
            return None
        return stock.short_interest.percent or 0.0
    return getattr(stock.metrics, metric, None)


def _show(metric: str, value: float) -> str:
    return f"{value * 100:.1f}%" if metric in PERCENT_METRICS else f"{value:,.2f}".rstrip("0").rstrip(".")


def check(stock: StockSnapshot, thesis: str | None, watch: str | None) -> Thesis | None:
    """This week's verdict on the stock's thesis; None when it has neither thesis nor rule."""
    if not thesis and not watch:
        return None
    result = Thesis(text=thesis, watch=watch)
    if not watch:
        return result
    conditions = parse_watch(watch)
    if conditions is None:
        result.note = f'Could not read the rule "{watch}". Write it like "operating_margin > 6%".'
        return result
    verdicts = []
    for condition in conditions:
        label = LABELS[condition.metric]
        target = f"{condition.op} {_show(condition.metric, condition.threshold)}"
        value = metric_value(stock, condition.metric) if stock.has_prices else None
        if value is None:
            result.checks.append(ThesisCheck(text=f"{label} is not available (rule: {target})", holds=None))
            verdicts.append(None)
            continue
        holds = _OPERATORS[condition.op](value, condition.threshold)
        result.checks.append(ThesisCheck(text=f"{label} {_show(condition.metric, value)} (rule: {target})", holds=holds))
        verdicts.append(holds)
    if any(verdict is False for verdict in verdicts):
        result.holds = False
    elif all(verdict is True for verdict in verdicts):
        result.holds = True
    return result
