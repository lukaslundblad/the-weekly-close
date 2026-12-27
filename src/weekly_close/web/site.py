"""The web edition: a static site with one page per week and an archive.

Layout of the site folder (``output/site/`` by default)::

    index.html              the archive: latest summary, then every week
    latest/index.html       redirects to the newest week
    2026-49/report.json     the week's data (a copy of the run's .json)
    2026-49/graphs/*.png    the week's static charts
    2026-49/index.html      the week's page, rendered from report.json
    feed.xml                an Atom feed of the latest weeks
    dashboard/index.html    every stock's numbers over all stored weeks
    tips/index.html         this week's tips and how earlier ones did

Every page is rebuilt from the stored ``report.json`` on each build, so a
template change reaches old weeks too. Adding a week whose folder already
exists replaces it (a re-run in the same week wins). The folder is plain
static files: any static host can serve it. Nothing here publishes it.
"""
from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from weekly_close.paths import OUTPUT_DIR
from weekly_close.report.clean import clean
from weekly_close.report.model import WeeklyReport
from weekly_close.report.render import render_archive, render_dashboard, render_tips, render_web_edition, stock_names, tips_hidden, with_names
from weekly_close.web.dashboard import dashboard_data
from weekly_close.web.feed import FEED_NAME, render_feed, site_url
from weekly_close.web.tips import tips_page

log = logging.getLogger(__name__)

SITE_DIR = OUTPUT_DIR / "site"
REPORT_NAME = "report.json"
_SLUG_RE = re.compile(r"^\d{4}-\d{2}$")


@dataclass
class Edition:
    """One week of the site, as listed on the archive page."""

    slug: str  # "2026-49"
    week: int
    week_year: int
    prices_as_of: str
    stocks: int
    summary: list[str] = field(default_factory=list)
    generated: str = ""  # "YYYY-MM-DD HH:MM:SS", local time


def week_slug(report: WeeklyReport) -> str:
    """The week's folder name: ISO year and week, e.g. ``2026-49``."""
    return f"{report.week_year:04d}-{report.week:02d}"


def _copy_chart(chart: str | None, source_dir: Path, target_dir: Path) -> str | None:
    """Copy one chart next to the week's page; None if it is missing or unsafe."""
    if not chart:
        return None
    relative = Path(chart)
    if relative.is_absolute() or ".." in relative.parts:
        log.warning("skipping chart outside the report folder: %s", chart)
        return None
    source = source_dir / relative
    if not source.is_file():
        log.warning("chart not found, left out of the web edition: %s", source)
        return None
    target = target_dir / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return relative.as_posix()


def add_edition(report_json: Path, site_dir: Path = SITE_DIR) -> Path:
    """Copy a run's report data and charts into the site as its week; returns the week folder.

    Charts are looked up relative to the report file, as the report links them.
    Charts that are missing are dropped from the stored copy, so the page has
    no broken images.
    """
    report_json = Path(report_json)
    report = WeeklyReport.load(report_json)
    week_dir = Path(site_dir) / week_slug(report)
    if week_dir.exists():
        shutil.rmtree(week_dir)
    week_dir.mkdir(parents=True)
    source_dir = report_json.parent
    for index in report.indexes:
        index.chart = _copy_chart(index.chart, source_dir, week_dir)
    for stock in report.stocks:
        stock.chart = _copy_chart(stock.chart, source_dir, week_dir)
    if tips_hidden():
        report.tips, report.tips_rule, report.tips_result = [], 0, None
    report.save(week_dir / REPORT_NAME)
    return week_dir


def load_editions(site_dir: Path = SITE_DIR) -> list[tuple[Edition, WeeklyReport]]:
    """Every week stored in the site, newest first. Unreadable weeks are skipped."""
    editions = []
    for data_path in sorted(Path(site_dir).glob(f"*/{REPORT_NAME}")):
        slug = data_path.parent.name
        if not _SLUG_RE.match(slug):
            continue
        try:
            report = WeeklyReport.load(data_path)
        except (OSError, ValueError, TypeError) as exc:
            log.warning("skipping %s: %r", data_path, exc)
            continue
        names = stock_names(report)
        editions.append((
            Edition(
                slug=slug,
                week=report.week,
                week_year=report.week_year,
                prices_as_of=report.prices_as_of,
                stocks=len(report.stocks),
                summary=[with_names(line, names) for line in report.week_summary],
                generated=report.generated,
            ),
            report,
        ))
    editions.sort(key=lambda item: item[0].slug, reverse=True)
    return editions


_REDIRECT = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex, nofollow">
<meta http-equiv="refresh" content="0; url=../{slug}/index.html">
<link rel="canonical" href="../{slug}/index.html">
<title>The Weekly Close: latest edition</title>
</head>
<body><p><a href="../{slug}/index.html">Go to the latest edition (week {week}, {week_year})</a>.</p></body>
</html>
"""


def build_site(site_dir: Path = SITE_DIR, audience: str = "standard") -> list[Edition]:
    """Render every week's page, the archive and the ``latest/`` redirect.

    ``audience="beginner"`` renders the week pages in beginner mode.

    Returns the editions, newest first.
    """
    site_dir = Path(site_dir)
    site_dir.mkdir(parents=True, exist_ok=True)
    loaded = load_editions(site_dir)
    editions = [edition for edition, _ in loaded]
    for edition, report in loaded:
        clean(report, edition.slug)  # stored weeks may predate the checks at collection
    for position, (edition, report) in enumerate(loaded):
        following = editions[position - 1] if position > 0 else None
        previous = editions[position + 1] if position + 1 < len(editions) else None
        try:
            page = render_web_edition(report, previous=previous, following=following, audience=audience)
        except Exception as exc:
            if position == 0:
                raise  # Never publish a site without this week's page: fail, so the live site stays as it is.
            log.warning("could not rebuild %s, its page is left as it was: %r", edition.slug, exc)
            continue
        (site_dir / edition.slug / "index.html").write_text(page, encoding="utf-8")
    (site_dir / "index.html").write_text(render_archive(editions), encoding="utf-8")
    (site_dir / FEED_NAME).write_text(render_feed(editions, site_url()), encoding="utf-8")
    dashboard_dir = site_dir / "dashboard"
    dashboard_dir.mkdir(exist_ok=True)
    data = dashboard_data([(edition.slug, report) for edition, report in loaded])
    (dashboard_dir / "index.html").write_text(render_dashboard(data), encoding="utf-8")
    tips_dir = site_dir / "tips"
    if tips_hidden():
        shutil.rmtree(tips_dir, ignore_errors=True)
    else:
        tips_dir.mkdir(exist_ok=True)
        tips = tips_page([(edition.slug, report) for edition, report in loaded])
        (tips_dir / "index.html").write_text(render_tips(tips), encoding="utf-8")
    latest_dir = site_dir / "latest"
    if editions:
        latest = editions[0]
        latest_dir.mkdir(exist_ok=True)
        (latest_dir / "index.html").write_text(
            _REDIRECT.format(slug=latest.slug, week=latest.week, week_year=latest.week_year), encoding="utf-8"
        )
    elif latest_dir.exists():
        shutil.rmtree(latest_dir)
    return editions


def open_edition(report_json: Path | None, site_dir: Path = SITE_DIR, audience: str = "standard", opener=None) -> Path | None:
    """Add a report to the site, rebuild it, and open the newest week in the browser.

    The pages link to ``index.html`` files directly, so they work opened from
    disk, without a web server. Returns the page opened, or None when the site
    has no edition. ``opener`` takes a URL (default: ``webbrowser.open``).
    """
    if report_json is not None:
        add_edition(Path(report_json), site_dir)
    editions = build_site(site_dir, audience)
    if not editions:
        return None
    page = (Path(site_dir) / editions[0].slug / "index.html").resolve()
    if opener is None:
        import webbrowser

        opener = webbrowser.open
    opener(page.as_uri())
    return page
