"""Turn a `WeeklyReport` into Markdown or HTML with Jinja2 templates.

The templates live in ``report/templates/``. Number formatting comes from
``formatting.py`` through filters, so both outputs read the same. A new
output (HTML email, beginner mode) is a new template over the same data.
"""
from __future__ import annotations

import os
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
from weekly_close.report.explain import AUDIENCES, Explanation, explain_report, terms_used
from weekly_close.report.glossary import load_glossary
from weekly_close.report.html import BEGINNER_STYLE, STYLE, WEB_STYLE, color_changes
from weekly_close.report.model import StockSnapshot, WeeklyReport
from weekly_close.report.sparkline import sparkline_svg
from weekly_close.world import format_world_change, format_world_last, world_flag

# English names, independent of the computer's locale setting.
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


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


# Terms beginner mode always explains, because every report uses them.
ALWAYS_EXPLAINED = ("omxs30", "change")


def report_audience(audience: str | None = None) -> str:
    """``standard`` or ``beginner``: the argument, else ``WEEKLY_CLOSE_AUDIENCE``."""
    value = (audience or os.environ.get("WEEKLY_CLOSE_AUDIENCE") or "standard").strip().lower()
    return check_audience(value)


def check_audience(audience: str) -> str:
    if audience not in AUDIENCES:
        raise ValueError(f"unknown audience {audience!r}; use one of {', '.join(AUDIENCES)}")
    return audience


def _beginner_context(report: WeeklyReport, audience: str) -> dict:
    """What the templates need for beginner mode; empty lines and words otherwise."""
    if check_audience(audience) != "beginner":
        return {"beginner": False, "explanations": {}, "words": [], "glossary": {}}
    glossary = load_glossary()
    explanations = explain_report(report)
    words = [glossary[key] for key in terms_used(explanations, ALWAYS_EXPLAINED) if key in glossary]
    return {
        "beginner": True,
        "explanations": explanations,
        "words": [term for term in words if term.plain],
        "glossary": {key: term for key, term in glossary.terms.items() if term.plain},
    }


def render_stock_markdown(stock: StockSnapshot, explain: list[Explanation] | None = None) -> str:
    """One stock's section, as saved per stock in the database."""
    text = _env("md").get_template("stock.md.j2").render(
        s=stock, m=stock.metrics, explain=explain or []
    ).rstrip("\n")
    return text if stock.error else text + "\n"


def render_markdown(report: WeeklyReport, audience: str = "standard") -> str:
    """The Markdown report; ``audience="beginner"`` adds plain lines and a word list."""
    context = _beginner_context(report, audience)
    explanations = context["explanations"]
    text = _env("md").get_template("report.md.j2").render(
        r=report,
        standouts=_standouts(report),
        stock_markdown=lambda stock: render_stock_markdown(stock, explanations.get(stock.ticker)),
        **context,
    )
    # The template ends every stock with a blank line; the file ends after one newline.
    return text[:-1] if text.endswith("\n") else text


def render_html(report: WeeklyReport, audience: str = "standard") -> str:
    """The desktop page: overview in two columns, one card per stock.

    For beginners, each card gets "What this means" lines, terms get an "i"
    button that opens their definition, and a switch hides the plain lines.
    """
    context = _beginner_context(report, audience)
    style = STYLE + BEGINNER_STYLE if context["beginner"] else STYLE
    return _env("html").get_template("report.html.j2").render(
        r=report, standouts=_standouts(report), style=style, **context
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


def render_web_edition(
    report: WeeklyReport, previous=None, following=None, audience: str = "standard"
) -> str:
    """The week's page on the web: the desktop page plus archive links and live charts.

    ``previous`` and ``following`` are the neighbouring editions (objects with
    ``slug`` and ``week``), or None. ``audience="beginner"`` adds the
    plain-language notes and definitions, as on the desktop page.
    """
    context = _beginner_context(report, audience)
    return _env("html").get_template("web.html.j2").render(
        r=report,
        standouts=_standouts(report),
        style=STYLE + BEGINNER_STYLE if context["beginner"] else STYLE,
        web_style=WEB_STYLE,
        previous=previous,
        following=following,
        series=price_series(report),
        **context,
    )


def render_archive(editions) -> str:
    """The site's front page: the latest edition's summary and every week, newest first."""
    return _env("html").get_template("archive.html.j2").render(
        editions=list(editions), style=STYLE, web_style=WEB_STYLE
    )
