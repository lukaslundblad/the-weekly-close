"""An Atom feed of the web edition (``feed.xml``), so a feed reader picks up each new week.

Each entry is one week: its title, link and the two-minute summary. Feed
readers want absolute links; with ``WEEKLY_CLOSE_EDITION_URL`` set (the
site's public address, e.g. ``https://example.pages.dev/``) the feed uses
it, otherwise links are relative to the feed itself.
"""
from __future__ import annotations

import os
from datetime import datetime
from xml.sax.saxutils import escape, quoteattr
from zoneinfo import ZoneInfo

from weekly_close.report.render import inline_markdown

SITE_URL_VARIABLE = "WEEKLY_CLOSE_EDITION_URL"
FEED_NAME = "feed.xml"
MAX_ENTRIES = 20
# Reports record local time without a zone; the scheduled run uses Stockholm time.
REPORT_ZONE = ZoneInfo("Europe/Stockholm")


def site_url(env=None) -> str | None:
    """The site's base address with a trailing slash, from the environment; None when unset.

    A ``/latest/`` address (as used for the phone push) is turned into the site root.
    """
    env = os.environ if env is None else env
    url = (env.get(SITE_URL_VARIABLE) or "").strip()
    if not url:
        return None
    url = url.rstrip("/")
    if url.endswith("/latest"):
        url = url[: -len("/latest")]
    return url + "/"


def _timestamp(generated: str) -> str:
    """"2026-12-06 07:30:00" (Stockholm) as RFC 3339."""
    moment = datetime.strptime(generated, "%Y-%m-%d %H:%M:%S").replace(tzinfo=REPORT_ZONE)
    return moment.isoformat()


def render_feed(editions, base_url: str | None = None) -> str:
    """The Atom document for ``editions`` (newest first; objects with slug, week, week_year, generated, summary)."""
    editions = list(editions)[:MAX_ENTRIES]
    base = base_url or ""
    updated = _timestamp(editions[0].generated) if editions else "1970-01-01T00:00:00+00:00"
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        "<title>The Weekly Close</title>",
        "<subtitle>A weekly market briefing for a personal watchlist.</subtitle>",
        f"<id>{escape(base_url or 'tag:the-weekly-close,2026:feed')}</id>",
        f"<link rel=\"self\" href={quoteattr(base + FEED_NAME)}/>",
        f"<link rel=\"alternate\" type=\"text/html\" href={quoteattr(base or './')}/>",
        f"<updated>{updated}</updated>",
        "<author><name>The Weekly Close</name></author>",
    ]
    for edition in editions:
        items = "".join(f"<li>{inline_markdown(line)}</li>" for line in edition.summary)
        summary = f"<ul>{items}</ul>" if items else "<p>This week's edition.</p>"
        lines += [
            "<entry>",
            f"<title>Week {edition.week}, {edition.week_year}</title>",
            f"<id>tag:the-weekly-close,2026:{edition.slug}</id>",
            f"<link rel=\"alternate\" type=\"text/html\" href={quoteattr(base + edition.slug + '/')}/>",
            f"<updated>{_timestamp(edition.generated)}</updated>",
            f"<content type=\"html\">{escape(summary)}</content>",
            "</entry>",
        ]
    lines.append("</feed>")
    return "\n".join(lines) + "\n"
