"""The web edition's tips page: this week's tips, how last week's did, and the running score.

Built from the ``report.json`` each week folder keeps, like the dashboard.
A week's tips and results are never worked out again afterwards, so the score
is what was really published.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from weekly_close.report.model import TipsResult, WeeklyReport


@dataclass
class TipsScore:
    """All scored weeks of the current rule added up. Changes are averages per week."""

    weeks: int = 0
    buy: float | None = None
    sell: float | None = None
    everything: float | None = None  # the whole list
    index: float | None = None
    buy_right: int = 0
    buy_total: int = 0
    sell_right: int = 0
    sell_total: int = 0


@dataclass
class TipsPage:
    slug: str = ""
    report: WeeklyReport | None = None  # the newest edition
    score: TipsScore = field(default_factory=TipsScore)
    history: list[tuple[str, TipsResult]] = field(default_factory=list)  # (slug of the edition that scored them), newest first


def _mean(values: list[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def _hits(results: list[TipsResult], call: str) -> tuple[int, int]:
    known = [tip.right for result in results for tip in result.tips if tip.call == call and tip.right is not None]
    return sum(known), len(known)


def total_score(results: list[TipsResult]) -> TipsScore:
    buy_right, buy_total = _hits(results, "buy")
    sell_right, sell_total = _hits(results, "sell")
    return TipsScore(
        weeks=len(results),
        buy=_mean([result.average("buy") for result in results]),
        sell=_mean([result.average("sell") for result in results]),
        everything=_mean([result.list_change for result in results]),
        index=_mean([result.index_change for result in results]),
        buy_right=buy_right, buy_total=buy_total, sell_right=sell_right, sell_total=sell_total,
    )


def tips_page(reports: list[tuple[str, WeeklyReport]]) -> TipsPage:
    """``reports`` as (slug, report) pairs in any order."""
    ordered = sorted(reports, key=lambda pair: pair[0], reverse=True)
    if not ordered:
        return TipsPage()
    slug, newest = ordered[0]
    history = [(own, report.tips_result) for own, report in ordered if report.tips_result is not None]
    # Another rule's weeks say nothing about this one's.
    rule = newest.tips_rule or (history[0][1].rule if history else 0)
    history = [(own, result) for own, result in history if result.rule == rule]
    return TipsPage(slug=slug, report=newest, score=total_score([result for _, result in history]), history=history)
