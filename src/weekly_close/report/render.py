"""Turn a `WeeklyReport` into Markdown or HTML with Jinja2 templates.

The templates live in ``report/templates/``. Number formatting comes from
``formatting.py`` through filters, so both outputs read the same. A new
output (HTML email, beginner mode) is a new template over the same data.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from functools import cache

import jinja2
import markdown as markdown_lib
from markupsafe import Markup, escape

from weekly_close.report.formatting import (
    direction,
    format_compact,
    format_count,
    format_basis_points,
    format_currency,
    format_f_score,
    format_net_debt,
    format_times,
    format_fraction,
    format_points,
    format_ratio,
    heading_anchor,
    text_direction,
)
from weekly_close.report.explain import AUDIENCES, Explanation, explain_report, terms_used
from weekly_close.report.glossary import load_glossary
from weekly_close.report.html import BEGINNER_STYLE, STYLE, WEB_STYLE, color_changes
from weekly_close.report import dividends as dividend_words
from weekly_close.report import first_look as first_look_words
from weekly_close.report import peers as peer_words
from weekly_close.report.insiders import buying_text
from weekly_close.report.results import results_text
from weekly_close.report.model import Event, StockSnapshot, WeeklyReport, WorldMarkets, WorldMove
from weekly_close.report.sparkline import sparkline_svg
from weekly_close.report.spread import spread_lines
from weekly_close.report import tips as tip_words
from weekly_close.report.year import year_lines, year_note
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
    """A score as five steps filled up to its value, and an arrow when it moved."""
    if score.value is None:
        return Markup('<span class="hint">not ranked</span>')
    label = f"{score.value} of 5"
    arrow = ""
    if score.previous is not None and score.previous != score.value:
        direction_word = "up" if score.value > score.previous else "down"
        label += f", {direction_word} from {score.previous}"
        arrow = f'<span class="move {direction_word}" aria-hidden="true">{"↑" if direction_word == "up" else "↓"}</span>'
    dots = "".join('<i class="on"></i>' if n <= score.value else "<i></i>" for n in range(1, 6))
    return Markup(f'<span class="dots" role="img" aria-label="{escape(label)}">{dots}</span>{arrow}')


QUIET_WEEK = "A quiet week: no signals, and no big moves in the numbers."


def headline(stock: StockSnapshot) -> str:
    """The card's one "What changed" line: this week's first signal, else the
    biggest change since the stored week, else the price context."""
    for lines in (stock.signals, stock.changes, stock.context):
        if lines:
            return lines[0]
    return QUIET_WEEK


def quiet_week(report: WeeklyReport) -> str:
    """The "Signals this week" line when there are none; says what could not be checked."""
    kinds = "large moves, new highs or lows, or financial reports"
    silent = report.insiders_failed
    text = f"Nothing stood out among your stocks this week: no {'' if silent else 'insider buying, '}{kinds}."
    if silent:
        text += " Insider purchases could not be checked: Finansinspektionen's register did not answer."
    unchecked = [stock.ticker for stock in report.stocks if not stock.has_prices]
    if unchecked:
        text += f" Not checked: {', '.join(unchecked)}."
    return text


def summary_parts(line: str) -> tuple[str, str]:
    """A two-minute summary line as its label and its sentence: "**Markets this week:** ..."."""
    match = re.match(r"\*\*(.+?):\*\*\s*(.*)", line, re.DOTALL)
    if match is None:
        return "", line
    return match.group(1), match.group(2)[:1].upper() + match.group(2)[1:]


def summary_beside_figures(report: WeeklyReport) -> list[str]:
    """The two-minute summary without the lines that ``key_figures`` already shows above it."""
    shown = {figure.name for figure in key_figures(report)}
    repeated = set()
    if any(index.name in shown for index in report.indexes):
        repeated.add("Markets this week")
    if WATCHLIST_FIGURE in shown:
        repeated.add("Your watchlist")
    return [line for line in report.week_summary if summary_parts(line)[0] not in repeated]


def stock_names(report: WeeklyReport) -> dict[str, str]:
    """Each stock's company name, or its ticker when there is none."""
    return {stock.ticker: stock.name or stock.ticker for stock in report.stocks}


# Stockholm closes at 17:30; the closing auction and Yahoo's delay need a little more.
MARKET_CLOSED_AFTER = "18:00"


def prices_line(report: WeeklyReport) -> str:
    """When the prices are from; says so when the report was made while the market was still open."""
    day, clock = report.generated[:10], report.generated[11:16]
    if day == report.prices_as_of and clock and clock < MARKET_CLOSED_AFTER:
        return f"Prices at {clock} on {long_date(day)}, before the close"
    return f"Prices as of {long_date(report.prices_as_of)}"


def with_names(text: str, names: dict[str, str]) -> str:
    """The text with each ticker written as its company name."""
    for ticker in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<![\w.-]){re.escape(ticker)}(?![\w-])", lambda _, name=names[ticker]: name, text)
    return text


_NEXT_REPORT_RE = re.compile(r"Next report: (\d{4}-\d{2}-\d{2})")


def next_reports(report: WeeklyReport, count: int = 4) -> list[Event]:
    """The stocks' next results days, soonest first, for weeks with nothing in "Coming up"."""
    events = [
        Event(match.group(1), stock.ticker, "reports results")
        for stock in report.stocks
        for line in stock.earnings
        if (match := _NEXT_REPORT_RE.match(line)) and match.group(1) >= report.generated[:10]
    ]
    return sorted(events, key=lambda event: event.day)[:count]


def today_changes(report: WeeklyReport) -> dict[str, float | None]:
    return {stock.ticker: stock.performance.today for stock in report.stocks}


@dataclass(frozen=True)
class KeyFigure:
    """One number in the strip at the top of the web edition: a week's change and a line of context."""

    name: str
    change: float
    note: str


WATCHLIST_FIGURE = "Your stocks, average"


def key_figures(report: WeeklyReport) -> list[KeyFigure]:
    """The week in four numbers: the two indexes, the watchlist's average and the dollar in kronor."""
    figures = [
        KeyFigure(index.name, index.performance.one_week, f"{format_fraction(index.performance.six_months, signed=True)} in 6 months")
        for index in report.indexes
        if index.performance is not None and index.performance.one_week is not None
    ]
    weeks = [row.one_week for row in report.overview if row.one_week is not None]
    if weeks:
        risers = sum(1 for week in weeks if week > 0)
        figures.append(KeyFigure(WATCHLIST_FIGURE, sum(weeks) / len(weeks), f"{risers} of {len(weeks)} rose"))
    dollar = next((move for move in report.world.moves if move.symbol == "SEK=X" and move.week is not None), None)
    if dollar is not None:
        figures.append(KeyFigure(dollar.name, dollar.week, f"now {format_world_last(dollar)}"))
    return figures


# The web edition's market tables, in two columns. A market in no group is
# listed under "Other", so a new one in world.py can't go missing.
MARKET_GROUPS = (
    (("Stock markets", ("^OMX", "^STOXX", "^GDAXI", "^FTSE", "^GSPC", "^IXIC", "^N225", "^HSI")),),
    (("Currencies", ("SEK=X", "EURSEK=X")), ("Commodities, rates, volatility", ("BZ=F", "GC=F", "^TNX", "^VIX"))),
)


@dataclass(frozen=True)
class MarketGroup:
    name: str
    moves: list[WorldMove]


def market_columns(world: WorldMarkets) -> list[list[MarketGroup]]:
    """The world markets grouped for two side-by-side columns; groups without data are left out."""
    by_symbol = {move.symbol: move for move in world.moves}
    columns = [
        [
            MarketGroup(name, moves)
            for name, symbols in column
            if (moves := [by_symbol[symbol] for symbol in symbols if symbol in by_symbol])
        ]
        for column in MARKET_GROUPS
    ]
    grouped = {symbol for column in MARKET_GROUPS for _, symbols in column for symbol in symbols}
    other = [move for move in world.moves if move.symbol not in grouped]
    if other:
        columns[-1].append(MarketGroup("Other", other))
    return columns


def verdict(holds: bool | None) -> str:
    """A thesis check's result in one word."""
    return {True: "Holds", False: "Broken"}.get(holds, "Not checked")


def surprise_text(value: float | None) -> str:
    """An earnings surprise in words: "a 9.0% beat", "a 3.1% miss", "in line"."""
    if value is None:
        return "N/A"
    if abs(value) < 0.005:
        return "in line"
    if abs(value) >= 1:  # an estimate near zero makes the percentage meaningless ("an 808.4% miss")
        return f"far {'above' if value > 0 else 'below'} it"
    percent = f"{abs(value) * 100:.1f}%"
    article = "an" if percent.startswith(("8", "11.", "18.")) else "a"
    return f"{article} {percent} {'beat' if value > 0 else 'miss'}"


def revision_text(change: float) -> str:
    """How an average estimate moved: "+4.2%", or in words when it started near zero or changed sign."""
    if abs(change) >= 1:
        return f"sharply {'up' if change > 0 else 'down'}"
    return format_fraction(change, signed=True)


def lens_value(figure, currency: str | None = None) -> str:
    """A sector-lens figure in its unit: "13.2%", "3.1x", "312.00 SEK"."""
    if figure.unit == "percent":
        return f"{figure.value * 100:.1f}%"
    if figure.unit == "times":
        return f"{figure.value:.1f}x"
    return format_currency(figure.value, currency)


def nav_gap(value: float) -> str:
    """Price against NAV: "a 12.5% discount to NAV" or "a 3.0% premium to NAV"."""
    return f"a {abs(value) * 100:.1f}% {'discount' if value < 0 else 'premium'} to NAV"


def long_date(value: str | date) -> str:
    """"Friday 4 December 2026"."""
    try:
        day = date.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return str(value)
    return f"{DAY_NAMES[day.weekday()]} {day.day} {MONTH_NAMES[day.month - 1]} {day.year}"


def short_date(value: str | date) -> str:
    """"Thu 10 Dec"."""
    try:
        day = date.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return str(value)
    return f"{DAY_NAMES[day.weekday()][:3]} {day.day} {MONTH_NAMES[day.month - 1][:3]}"


def inline_markdown(text: str) -> str:
    """Short Markdown (bold, links) as HTML, with any raw HTML in it escaped."""
    html = markdown_lib.markdown(str(text).replace("<", "&lt;"), output_format="html")
    if html.startswith("<p>") and html.endswith("</p>"):
        html = html[3:-4]
    return html


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
# Inline styles for up/down in email, where <style> classes may be dropped.
_EMAIL_CHANGE_STYLES = {
    "up": 'class="wc-up" style="color:#1F5FA8;font-weight:600"',
    "down": 'class="wc-down" style="color:#B4530A;font-weight:600"',
}


def plain_text(text: str) -> str:
    """Short Markdown as plain text: emphasis dropped, links as "text (url)"."""
    text = _MD_LINK_RE.sub(r"\1 (\2)", str(text))
    return text.replace("**", "").replace("__", "")


def email_changes(html: str) -> str:
    """Like `color_changes`, with the colours inline for mail apps."""
    html = color_changes(html)
    for css, attributes in _EMAIL_CHANGE_STYLES.items():
        html = html.replace(f'<span class="{css}">', f"<span {attributes}>")
    return html


def _signed_amount(value: float | None, currency: str | None = None) -> str:
    """"+1,234.50 SEK"; "N/A" when missing."""
    if value is None:
        return "N/A"
    sign = "+" if value > 0 else "-" if value < 0 else ""
    return sign + format_currency(abs(value), currency)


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
        signed_or_dash=lambda value: "–" if value is None else format_fraction(value, signed=True),
        year_lines=year_lines,
        spread_lines=spread_lines,
        year_note=year_note,
        currency=format_currency,
        compact=format_compact,
        ratio=format_ratio,
        points=format_points,
        count=format_count,
        times=format_times,
        net_debt=format_net_debt,
        f_score=format_f_score,
        bp=format_basis_points,
        signed_amount=_signed_amount,
        anchor=heading_anchor,
        direction=direction,
        text_direction=text_direction,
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
        buying_text=buying_text,
        results_text=results_text,
        quiet_week=quiet_week,
        summary_parts=summary_parts,
        summary_beside_figures=summary_beside_figures,
        stock_names=stock_names,
        today_changes=today_changes,
        next_reports=next_reports,
        with_names=with_names,
        prices_line=prices_line,
        key_figures=key_figures,
        market_columns=market_columns,
        verdict=verdict,
        surprise=surprise_text,
        revision=revision_text,
        dividend_yield=dividend_words.table_yield,
        dividend_change=dividend_words.change,
        dividend_years=dividend_words.years_text,
        business_line=first_look_words.business_line,
        first_look_lines=first_look_words.lines,
        year_margin=first_look_words.margin,
        buybacks=dividend_words.buybacks,
        dividend_note=dividend_words.note,
        dividend_trend=dividend_words.trend_text,
        dividend_months=dividend_words.months_text,
        dividend_next=dividend_words.next_text,
        pays_dividend=dividend_words.pays,
        lens_value=lens_value,
        nav_gap=nav_gap,
        peer_price=peer_words.price_line,
        peer_business=peer_words.business_line,
        peer_columns=peer_words.columns,
        peer_value=peer_words.value_text,
        peer_middle=peer_words.middle_text,
        lens_name=lambda kind: {"investment": "investment company", "property": "property company"}.get(kind, kind),
        # Plain text is escaped first; Markup (from inline_md) is already safe.
        color_changes=lambda html: Markup(color_changes(str(escape(html)))),
        email_changes=lambda html: Markup(email_changes(str(escape(html)))),
        plain=plain_text,
    )
    env.filters.update(tip_reasons=tip_words.reasons_text, tips_result_line=tip_words.result_line)
    env.globals.update(tips_test=tip_words.TEST, tips_minimum=tip_words.MIN_STOCKS)
    env.tests["with_sales"] = first_look_words.has_sales
    env.tests["pays_dividend"] = dividend_words.pays
    env.globals["site_notice"] = site_notice
    env.globals["tips_hidden"] = tips_hidden
    env.globals.update(us_cfo_intro=US_CFO_INTRO, us_cfo_caution=US_CFO_CAUTION)
    return env


# What the list is, and what the test behind it (docs/insider-research.md) can and can't say.
US_CFO_INTRO = (
    "American companies whose finance chief (CFO) bought the company's shares in the last seven days. "
    "You don't follow these: they are names to look into, not tips."
)
US_CFO_CAUTION = (
    "In our test of 2006 to 2026, shares like these did on average about 3% better than similar ones over the next "
    "three months, before trading costs. Almost half did worse, and companies that have since left the market are "
    "missing from the test, so the real figure may be lower."
)


def tips_hidden() -> bool:
    """Whether the web edition leaves the tips out: ``WEEKLY_CLOSE_HIDE_TIPS=1`` (read at render time).

    The public demo sets it: the tips are only for the maintainer's own site.
    """
    return os.environ.get("WEEKLY_CLOSE_HIDE_TIPS", "").strip() == "1"


def site_notice() -> str:
    """A banner line for every web page, from ``WEEKLY_CLOSE_SITE_NOTICE`` (read at render time).

    The public demo uses it to say that its prices are sample data; unset, no banner.
    """
    return os.environ.get("WEEKLY_CLOSE_SITE_NOTICE", "").strip()


@cache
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
    """Beginner mode's lines and words, and whether the audience starts with them on."""
    glossary = load_glossary()
    explanations = explain_report(report)
    words = [glossary[key] for key in terms_used(explanations, ALWAYS_EXPLAINED) if key in glossary]
    return {
        "beginner": check_audience(audience) == "beginner",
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
    if not context["beginner"]:
        context.update(explanations={}, words=[])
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

    A button turns beginner mode on and off: "What this means" lines on each
    card, an "i" next to terms that opens their definition, and a word list.
    ``audience`` decides whether it starts on.
    """
    context = _beginner_context(report, audience)
    return _env("html").get_template("report.html.j2").render(
        r=report, standouts=_standouts(report), style=STYLE + BEGINNER_STYLE, **context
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
    ``slug`` and ``week``), or None. ``audience`` decides whether beginner mode
    starts on, as on the desktop page; the reader's last click on its button
    is remembered in the browser and wins.
    """
    context = _beginner_context(report, audience)
    return _env("html").get_template("web.html.j2").render(
        r=report,
        style=STYLE + BEGINNER_STYLE,
        web_style=WEB_STYLE,
        previous=previous,
        following=following,
        series=price_series(report),
        trend_closes={row.ticker: row.closes for row in report.overview},
        **context,
    )


def render_holdings(report: WeeklyReport, book) -> str:
    """The private holdings page (``holdings.py``); never part of the web edition."""
    return _env("html").get_template("holdings.html.j2").render(r=report, book=book, style=STYLE)


def render_dashboard(data: dict) -> str:
    """The web edition's dashboard page over every stored week (``web/dashboard.py``)."""
    return _env("html").get_template("dashboard.html.j2").render(data=data, style=STYLE, web_style=WEB_STYLE)


def render_tips(page) -> str:
    """The web edition's tips page (``web/tips.py``)."""
    return _env("html").get_template("tips.html.j2").render(page=page, style=STYLE, web_style=WEB_STYLE)


def render_archive(editions) -> str:
    """The site's front page: the latest edition's summary and every week, newest first."""
    return _env("html").get_template("archive.html.j2").render(
        editions=list(editions), style=STYLE, web_style=WEB_STYLE
    )


# The teaser lists at most this many "Coming up" events; the edition has them all.
EMAIL_COMING_UP_LIMIT = 5


def _email_context(report: WeeklyReport, edition_url: str | None) -> dict:
    currencies = sorted({row.currency for row in report.overview if row.currency})
    names = stock_names(report)
    preheader = plain_text(with_names(report.week_summary[0], names)) if report.week_summary else ""
    later = [] if report.coming_up else next_reports(report)
    return {
        "r": report,
        "names": names,
        "signalled": [stock for stock in report.stocks if stock.has_prices and stock.signals],
        "edition_url": edition_url,
        "coming_up": (report.coming_up or later)[:EMAIL_COMING_UP_LIMIT],
        "coming_later": bool(later),
        "currencies": currencies,
        "preheader": preheader,
    }


def render_email_html(report: WeeklyReport, edition_url: str | None = None) -> str:
    """The teaser email: two-minute summary, at-a-glance table, link to the edition."""
    return _env("html").get_template("email.html.j2").render(**_email_context(report, edition_url))


def render_email_text(report: WeeklyReport, edition_url: str | None = None) -> str:
    """The teaser as plain text, for mail apps that don't show HTML."""
    return _env("md").get_template("email.txt.j2").render(**_email_context(report, edition_url))


# Under every insider alert; what the backtest found is in docs/insider-signals.md.
INSIDER_NOTE = "A reason to look closer, never a call to buy. Not investment advice."


def render_insider_alert_html(alerts: list, today: date, web_url: str | None = None) -> str:
    """The daily insider alert (``insider_alert.py``) as an HTML email."""
    return _env("html").get_template("insider_alert.html.j2").render(
        alerts=alerts, today=today, web_url=web_url, insider_note=INSIDER_NOTE, bought=any(alert.buying for alert in alerts),
        sources=", ".join(sorted({alert.source for alert in alerts})),
    )


def render_insider_alert_text(alerts: list, today: date, web_url: str | None = None) -> str:
    """The alert as plain text, for mail apps that don't show HTML."""
    return _env("md").get_template("insider_alert.txt.j2").render(
        alerts=alerts, today=today, web_url=web_url, insider_note=INSIDER_NOTE, bought=any(alert.buying for alert in alerts),
        sources=", ".join(sorted({alert.source for alert in alerts})),
    )


RESULTS_NOTE = (
    "Earnings per share are counted the way analysts do, often without one-off items, so they can differ from "
    "the report's. The first day's move is a first reaction, nothing more. Not investment advice."
)


def render_results_html(results: list, today: date, web_url: str | None = None) -> str:
    """The results-day email (``results_day.py``) as HTML."""
    return _env("html").get_template("results_day.html.j2").render(
        results=results, today=today, web_url=web_url, results_note=RESULTS_NOTE
    )


def render_results_text(results: list, today: date, web_url: str | None = None) -> str:
    """The results-day email as plain text."""
    return _env("md").get_template("results_day.txt.j2").render(
        results=results, today=today, web_url=web_url, results_note=RESULTS_NOTE
    )
