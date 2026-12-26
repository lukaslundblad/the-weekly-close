"""Each week's numbers, kept so the next report can say what changed.

One small JSON file per ISO week, ``<state dir>/history/YYYY-WW.json``, next
to the seen-news memory (``WEEKLY_CLOSE_STATE_PATH``). A re-run in the same
week replaces that week's file. The files hold numbers only, no text, so they
stay small and can later feed trend charts or a dashboard.

``what_changed`` compares a stock with the newest earlier week and words the
moves that matter as short sentences. The thresholds are deliberately coarse:
the point is "worth a look", not every wobble.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from weekly_close.report.model import ComingReport, StockSnapshot, Tip, WeeklyReport
from weekly_close.seen_news import state_path

log = logging.getLogger(__name__)

HISTORY_VERSION = 2
# Counted another way in version 1 files (up to v0.3.0), so comparing them would show changes that didn't happen.
_RECOUNTED_METRICS = {"dividend_yield"}
_RECOUNTED_SCORES = {"Value"}
HISTORY_DIR_NAME = "history"
_FILE_RE = re.compile(r"^(\d{4})-(\d{2})\.json$")


def history_dir() -> Path:
    return state_path().parent / HISTORY_DIR_NAME


@dataclass
class StockRecord:
    """The numbers kept for one stock in one week. Fractions as in the report."""

    last_close: float | None = None
    one_week: float | None = None
    metrics: dict[str, float | None] = field(default_factory=dict)
    short_interest: float | None = None
    insider_buyers: int = 0
    scores: dict[str, int] = field(default_factory=dict)  # scorecard row name -> 1..5
    coming_report: ComingReport | None = None  # Yahoo drops the estimates once the company has reported


@dataclass
class WeekRecord:
    week: int
    week_year: int
    prices_as_of: str
    stocks: dict[str, StockRecord] = field(default_factory=dict)
    tips: list[Tip] = field(default_factory=list)
    tips_rule: int = 0

    @property
    def slug(self) -> str:
        return f"{self.week_year:04d}-{self.week:02d}"

    @property
    def label(self) -> str:
        return f"week {self.week}"


def record_for(report: WeeklyReport) -> WeekRecord:
    """The numbers of every stock with prices in ``report``."""
    record = WeekRecord(week=report.week, week_year=report.week_year, prices_as_of=report.prices_as_of,
                        tips=report.tips, tips_rule=report.tips_rule)
    for stock in report.stocks:
        if not stock.has_prices:
            continue
        record.stocks[stock.ticker] = StockRecord(
            last_close=stock.last_close,
            one_week=stock.performance.one_week,
            metrics={key: value for key, value in asdict(stock.metrics).items() if value is not None},
            short_interest=stock.short_interest.percent if stock.short_interest else None,
            insider_buyers=stock.insider_buying.people if stock.insider_buying else 0,
            scores={score.name: score.value for score in stock.scorecard if score.value is not None},
            coming_report=stock.coming_report,
        )
    return record


def _to_dict(record: WeekRecord) -> dict:
    return {"version": HISTORY_VERSION, **asdict(record)}


def _coming_report(data) -> ComingReport | None:
    if not isinstance(data, dict) or not isinstance(data.get("day"), str):
        return None
    numbers = {
        key: float(value)
        for key in ("eps", "eps_year_ago", "revenue", "revenue_year_ago")
        if isinstance(value := data.get(key), (int, float))
    }
    return ComingReport(day=data["day"], **numbers)


def _tips(items) -> list[Tip]:
    """The week's tips, as much of them as scoring needs."""
    return [
        Tip(ticker=item["ticker"], call=item["call"], name=item.get("name"), price=item.get("price"), currency=item.get("currency"))
        for item in (items if isinstance(items, list) else [])
        if isinstance(item, dict) and isinstance(item.get("ticker"), str) and item.get("call") in ("buy", "sell")
    ]


def announced_reports(slug: str, directory: Path | None = None) -> dict[str, ComingReport]:
    """The reports that were still to come in the newest week before ``slug``, by ticker."""
    before = previous_week(slug, load_weeks(directory))
    stocks = before.stocks.items() if before else ()
    return {ticker: stock.coming_report for ticker, stock in stocks if stock.coming_report}


def stocks_seen_before(slug: str, directory: Path | None = None) -> set[str] | None:
    """Every stock in the weeks before ``slug``; None without earlier weeks, when nothing can be called new."""
    earlier = [week for week in load_weeks(directory) if week.slug < slug and week.stocks]
    return {ticker for week in earlier for ticker in week.stocks} if earlier else None


def _from_dict(data: dict) -> WeekRecord | None:
    if not isinstance(data, dict) or data.get("version") not in (1, HISTORY_VERSION):
        return None
    metrics_left_out, scores_left_out = (_RECOUNTED_METRICS, _RECOUNTED_SCORES) if data["version"] == 1 else ((), ())
    try:
        stocks = {
            str(ticker): StockRecord(
                last_close=item.get("last_close"),
                one_week=item.get("one_week"),
                metrics={k: v for k, v in (item.get("metrics") or {}).items() if k not in metrics_left_out},
                short_interest=item.get("short_interest"),
                insider_buyers=int(item.get("insider_buyers") or 0),
                scores={str(k): int(v) for k, v in (item.get("scores") or {}).items() if k not in scores_left_out},
                coming_report=_coming_report(item.get("coming_report")),
            )
            for ticker, item in (data.get("stocks") or {}).items()
            if isinstance(item, dict)
        }
        return WeekRecord(
            week=int(data["week"]),
            week_year=int(data["week_year"]),
            prices_as_of=str(data.get("prices_as_of") or ""),
            stocks=stocks,
            tips=_tips(data.get("tips")),
            tips_rule=int(data.get("tips_rule") or 0),
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def save_week(record: WeekRecord, directory: Path | None = None) -> Path:
    """Write the week's file atomically; returns its path."""
    directory = history_dir() if directory is None else Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record.slug}.json"
    text = json.dumps(_to_dict(record), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    handle, temp_name = tempfile.mkstemp(dir=directory, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    return path


def load_weeks(directory: Path | None = None) -> list[WeekRecord]:
    """Every stored week, oldest first. Unreadable files are skipped."""
    directory = history_dir() if directory is None else Path(directory)
    if not directory.is_dir():
        return []
    weeks = []
    for path in sorted(directory.iterdir()):
        if not _FILE_RE.match(path.name):
            continue
        try:
            record = _from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            log.warning("skipping history file %s: %r", path, exc)
            continue
        if record is not None:
            weeks.append(record)
    weeks.sort(key=lambda record: record.slug)
    return weeks


def previous_week(slug: str, weeks: list[WeekRecord]) -> WeekRecord | None:
    """The newest stored week before ``slug`` ("2026-49"), if any."""
    earlier = [record for record in weeks if record.slug < slug]
    return earlier[-1] if earlier else None


# What counts as a change worth a sentence. Ratios: a relative move of at least
# RATIO_CHANGE (10%). Fractions such as margins: an absolute move in
# percentage points.
RATIO_CHANGE = 0.10
RATIO_METRICS = {"pe_ratio": "P/E", "ev_to_ebit": "EV/EBIT"}
POINT_METRICS = {
    "operating_margin": ("Operating margin", 0.005),
    "roic": ("ROIC", 0.01),
    "gross_profit_to_assets": ("Gross profit to assets", 0.01),
    "dividend_yield": ("Dividend yield", 0.0025),
}


def _verb(before: float, after: float) -> str:
    return "rose" if after > before else "fell"


def what_changed(stock: StockSnapshot, before: StockRecord) -> list[str]:
    """Sentences on the numbers that moved since the stored week ``before``.

    The report names that week in the heading ("What changed since week 48").
    """
    lines = []
    now = asdict(stock.metrics)
    for key, label in RATIO_METRICS.items():
        old, new = before.metrics.get(key), now.get(key)
        if old is None or new is None or old <= 0 or new <= 0:
            continue
        if abs(new / old - 1) >= RATIO_CHANGE:
            lines.append(f"{label} {_verb(old, new)} from {old:.1f} to {new:.1f}.")
    for key, (label, threshold) in POINT_METRICS.items():
        old, new = before.metrics.get(key), now.get(key)
        if old is None or new is None or abs(new - old) < threshold:
            continue
        lines.append(f"{label} {_verb(old, new)} from {old * 100:.1f}% to {new * 100:.1f}%.")
    old, new = before.metrics.get("momentum_12_1"), now.get("momentum_12_1")
    if old is not None and new is not None and (old < 0) != (new < 0):
        lines.append(f"12-1 month momentum turned {'positive' if new >= 0 else 'negative'} ({new * 100:+.1f}%).")
    buyers = stock.insider_buying.people if stock.insider_buying else 0
    if buyers and not before.insider_buyers:
        lines.append(f"Insider buying started: {buyers} {'insider' if buyers == 1 else 'insiders'} bought shares.")
    return lines


def apply_history(report: WeeklyReport, directory: Path | None = None) -> WeekRecord | None:
    """Fill each stock's ``changes`` and previous scores from the newest earlier week, then store this week.

    Returns the earlier week used, or None. Never raises: history is a bonus.
    """
    try:
        weeks = load_weeks(directory)
        record = record_for(report)
        before = previous_week(record.slug, weeks)
        if before is not None:
            for stock in report.stocks:
                stored = before.stocks.get(stock.ticker)
                if stock.has_prices and stored is not None:
                    stock.changes = what_changed(stock, stored)
                    stock.changes_since = before.label
                    for score in stock.scorecard:
                        score.previous = stored.scores.get(score.name)
        save_week(record, directory)
        return before
    except Exception as exc:
        log.warning("could not use or save the metric history: %r", exc)
        return None
