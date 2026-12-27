"""One company's quarterly results as the results-day email shows them: the data and the wording.

Pure functions. Facts only: how the numbers compare with last year and with
what analysts expected, and what the share price did. No verdict.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from weekly_close.report.formatting import format_compact, format_number

# Closer than this to the estimate is "in line".
IN_LINE = 0.01
# Beyond this a percentage says little: the base was close to zero.
LARGEST_PERCENT = 2.0


@dataclass(frozen=True)
class Figure:
    key: str  # "sales", "operating_profit", "net_profit" or "eps"
    title: str
    now: float
    year_ago: float | None = None
    expected: float | None = None
    own: float | None = None  # earnings per share as the company states them, when analysts count differently

    @property
    def change(self) -> float | None:
        return growth(self.now, self.year_ago)

    def show(self, value: float | None) -> str:
        if value is None:
            return ""
        return format_number(value) if self.key == "eps" else format_compact(value)


@dataclass(frozen=True)
class Reaction:
    """The share's move from the close before the report, and the index's over the same days."""

    change: float
    index_change: float | None = None
    days: int = 1


@dataclass(frozen=True)
class Results:
    ticker: str
    name: str
    day: str
    quarter_end: str | None = None
    currency: str | None = None
    figures: list[Figure] = field(default_factory=list)
    expected_sales: float | None = None  # from before the report, for when Yahoo has no numbers yet
    expected_eps: float | None = None
    reaction: Reaction | None = None
    index_name: str | None = None
    price: float | None = None
    price_currency: str | None = None
    quoted: list[str] = field(default_factory=list)  # figures as the press release writes them
    release_title: str | None = None
    release_link: str | None = None
    investment_company: bool = False


def growth(now: float | None, before: float | None) -> float | None:
    """The change as a fraction; None from or to a loss, where a percentage misleads."""
    if now is None or before is None or before <= 0 or now < 0:
        return None
    return now / before - 1


def _percent(value: float) -> str:
    return f"{abs(value) * 100:.0f}%" if abs(value) >= 0.095 else f"{abs(value) * 100:.1f}%"


def against_expected(figure: Figure) -> str | None:
    """"Sales were 38.6B, 1.9% below the 39.3B analysts expected."; None without an estimate."""
    if figure.expected is None:
        return None
    start = f"{figure.title} were {figure.show(figure.now)}"
    expected = figure.show(figure.expected)
    difference = growth(figure.now, figure.expected)
    if figure.show(figure.now) == expected or (difference is not None and abs(difference) < IN_LINE):
        return f"{start}, in line with the {expected} analysts expected."
    side = "above" if figure.now > figure.expected else "below"
    size = f"{_percent(difference)} " if difference is not None and abs(difference) <= LARGEST_PERCENT else ""
    return f"{start}, {size}{side} the {expected} analysts expected."


def against_last_year(figure: Figure) -> str | None:
    if figure.year_ago is None:
        return None
    change = figure.change
    if change is None:
        if figure.now < 0 <= figure.year_ago:
            return f"{figure.title} turned into a loss from a profit a year earlier."
        if figure.year_ago < 0 <= figure.now:
            return f"{figure.title} was positive after a loss a year earlier."
        if figure.now < 0 and figure.year_ago < 0:
            return f"{figure.title} was negative, a {'larger' if figure.now < figure.year_ago else 'smaller'} loss than a year earlier."
        return None
    if abs(change) < 0.005:
        return f"{figure.title} was about the same as a year earlier."
    if change > LARGEST_PERCENT:
        return f"{figure.title} was {figure.now / figure.year_ago:.1f} times that of a year earlier."
    return f"{figure.title} {'rose' if change > 0 else 'fell'} {_percent(change)} from a year earlier."


def reaction_text(results: Results) -> str | None:
    """"The share fell 5.0% that day, while the Stockholm index rose 0.3%."."""
    if (reaction := results.reaction) is None:
        return None

    def moved(value: float) -> str:
        if abs(value) < 0.0005:
            return "stood still"
        return f"{'rose' if value > 0 else 'fell'} {abs(value) * 100:.1f}%"

    when = "that day" if reaction.days == 1 else "that day and the day after"
    text = f"The share {moved(reaction.change)} {when}"
    if reaction.index_change is not None and results.index_name:
        same = (reaction.change > 0) == (reaction.index_change > 0)
        text += f"{', and' if same else ', while'} {results.index_name} {moved(reaction.index_change)}"
    return text + "."


def results_text(results: Results) -> str:
    """The email's sentences about one report."""
    by_key = {figure.key: figure for figure in results.figures}
    sentences: list[str | None] = [
        against_expected(by_key[key]) for key in ("eps", "sales") if key in by_key
    ]
    if (eps := by_key.get("eps")) is not None and eps.own is not None and sentences[0]:
        sentences.insert(1, f"The company's own figure is {eps.show(eps.own)}: analysts often leave out one-off items.")
    if not results.figures:
        parts = []
        if results.expected_sales is not None:
            parts.append(f"sales of {format_compact(results.expected_sales)}")
        if results.expected_eps is not None:
            parts.append(f"earnings per share of {format_number(results.expected_eps)}")
        if parts:
            sentences.append(f"Analysts expected {' and '.join(parts)}.")
    profit = by_key.get("operating_profit") or by_key.get("net_profit")
    if profit is not None:
        sentences.append(against_last_year(profit))
    if results.figures and not any(sentences) and not results.investment_company:
        # Nothing to compare with: at least say what they were.
        sentences.append(" ".join(f"{figure.title}: {figure.show(figure.now)}." for figure in results.figures[:2]))
    if results.investment_company:
        sentences.append(
            "For an investment company the profit mostly follows the value of what it owns: "
            "look for net asset value per share in the report."
        )
    sentences.append(reaction_text(results))
    return " ".join(sentence for sentence in sentences if sentence)


def weekly_text(results: Results) -> str:
    """The weekly report's version: "Reported on 27 Jan. Earnings per share were ..."."""
    day = date.fromisoformat(results.day)
    return f"Reported on {day.day} {day:%b}. {results_text(results)}".strip()


def headline(results: list[Results]) -> str:
    """The email's subject."""
    if len(results) > 1:
        names = [r.name for r in results]
        return f"Results: {', '.join(names[:3])}" + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    only = results[0]
    if only.reaction is None:
        return f"{only.name} has reported"
    return f"{only.name} has reported: the share moved {only.reaction.change * 100:+.1f}%"
