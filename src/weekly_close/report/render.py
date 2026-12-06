"""Turn a `WeeklyReport` into Markdown or HTML with Jinja2 templates.

The templates live in ``report/templates/``. Number formatting comes from
``formatting.py`` through filters, so both outputs read the same. A new
output (HTML email, beginner mode) is a new template over the same data.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache

import jinja2
import markdown as markdown_lib
from markupsafe import Markup, escape

from weekly_close.report.formatting import (
    direction,
    format_compact,
    format_count,
    format_currency,
    format_fraction,
    format_points,
    format_ratio,
    heading_anchor,
)
from weekly_close.report.html import STYLE, WEB_STYLE, color_changes
from weekly_close.report.model import StockSnapshot, WeeklyReport
from weekly_close.report.sparkline import sparkline_svg
from weekly_close.world import format_world_change, format_world_last, world_flag

# English names, independent of the computer's locale setting.
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def score_text(score) -> str:
    """"4/5 (up from 3)", or "N/A" when the row could not be ranked."""
    if score.value is None:
        return "N/A"
    text = f"{score.value}/5"
    if score.previous is not None and score.previous != score.value:
        text += f" ({'up' if score.value > score.previous else 'down'} from {score.previous})"
    return text


def score_dots(score) -> Markup:
    """A scorecard row as five dots with the score's one filled, and an arrow when it moved."""
    if score.value is None:
        return Markup('<span class="hint">not ranked</span>')
    label = f"{score.value} of 5"
    arrow = ""
    if score.previous is not None and score.previous != score.value:
        direction_word = "up" if score.value > score.previous else "down"
        label += f", {direction_word} from {score.previous}"
        arrow = f'<span class="move {direction_word}" aria-hidden="true">{"↑" if direction_word == "up" else "↓"}</span>'
    dots = "".join('<i class="on"></i>' if n == score.value else "<i></i>" for n in range(1, 6))
    return Markup(f'<span class="dots" role="img" aria-label="{escape(label)}">{dots}</span>{arrow}')


QUIET_WEEK = "A quiet week: no signals, and no big moves in the numbers."


def headline(stock: StockSnapshot) -> str:
    """The card's one "What changed" line: this week's first signal, else the
    biggest change since the stored week, else the price context."""
    for lines in (stock.signals, stock.changes, stock.context):
        if lines:
            return lines[0]
    return QUIET_WEEK


def long_date(value: str | date) -> str:
    """"Friday 4 December 2026"."""
    day = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{DAY_NAMES[day.weekday()]} {day.day} {MONTH_NAMES[day.month - 1]} {day.year}"


def short_date(value: str | date) -> str:
    """"Thu 10 Dec"."""
    day = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{DAY_NAMES[day.weekday()][:3]} {day.day} {MONTH_NAMES[day.month - 1][:3]}"


def inline_markdown(text: str) -> str:
    """Short Markdown (bold, links) as HTML, with any raw HTML in it escaped."""
    html = markdown_lib.markdown(str(text).replace("<", "&lt;"), output_format="html")
    if html.startswith("<p>") and html.endswith("</p>"):
        html = html[3:-4]
    return html


def _environment(autoescape: bool) -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.PackageLoader("weekly_close.report", "templates"),
        autoescape=autoescape,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        undefined=jinja2.StrictUndefined,
    )
    env.filters.update(
        signed=lambda value: format_fraction(value, signed=True),
        percent=format_fraction,
        currency=format_currency,
        compact=format_compact,
        ratio=format_ratio,
        points=format_points,
        count=format_count,
        anchor=heading_anchor,
        direction=direction,
        long_date=long_date,
        short_date=short_date,
        world_change=format_world_change,
        world_last=format_world_last,
        world_flag=world_flag,
        inline_md=lambda text: Markup(inline_markdown(text)),
        sparkline=sparkline_svg,
        score_text=score_text,
        score_dots=score_dots,
        headline=headline,
        # Plain text is escaped first; Markup (from inline_md) is already safe.
        color_changes=lambda html: Markup(color_changes(str(escape(html)))),
    )
    return env


@lru_cache(maxsize=None)
def _env(kind: str) -> jinja2.Environment:
    return _environment(autoescape=kind == "html")


def _standouts(report: WeeklyReport) -> list[str]:
    by_symbol = {move.symbol: move for move in report.world.moves}
    return [
        f"{move.name} {format_world_change(move.week, move.change_kind)}"
        for move in (by_symbol[symbol] for symbol in report.world.standouts if symbol in by_symbol)
    ]


def render_stock_markdown(stock: StockSnapshot) -> str:
    """One stock's section, as saved per stock in the database."""
    text = _env("md").get_template("stock.md.j2").render(s=stock, m=stock.metrics).rstrip("\n")
    return text if stock.error else text + "\n"


def render_markdown(report: WeeklyReport) -> str:
    text = _env("md").get_template("report.md.j2").render(
        r=report, standouts=_standouts(report), stock_markdown=render_stock_markdown
    )
    # The template ends every stock with a blank line; the file ends after one newline.
    return text[:-1] if text.endswith("\n") else text


def render_html(report: WeeklyReport) -> str:
    """The desktop page: overview in two columns, one card per stock."""
    return _env("html").get_template("report.html.j2").render(
        r=report, standouts=_standouts(report), style=STYLE
    )


def price_series(report: WeeklyReport) -> list[dict]:
    """Each watchlist row's daily closes, for the web edition's interactive charts."""
    return [
        {
            "ticker": row.ticker,
            "anchor": heading_anchor(row.ticker),
            "currency": row.currency,
            "dates": row.dates,
            "closes": row.closes,
        }
        for row in report.overview
        if len(row.closes) >= 2 and len(row.dates) == len(row.closes)
    ]


def render_web_edition(report: WeeklyReport, previous=None, following=None) -> str:
    """The week's page on the web: the desktop page plus archive links and live charts.

    ``previous`` and ``following`` are the neighbouring editions (objects with
    ``slug`` and ``week``), or None.
    """
    return _env("html").get_template("web.html.j2").render(
        r=report,
        standouts=_standouts(report),
        style=STYLE,
        web_style=WEB_STYLE,
        previous=previous,
        following=following,
        series=price_series(report),
        trend_closes={row.ticker: row.closes for row in report.overview},
    )


def render_archive(editions) -> str:
    """The site's front page: the latest edition's summary and every week, newest first."""
    return _env("html").get_template("archive.html.j2").render(
        editions=list(editions), style=STYLE, web_style=WEB_STYLE
    )
