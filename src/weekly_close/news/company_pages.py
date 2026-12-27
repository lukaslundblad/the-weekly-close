"""Press releases from a company's own investor pages.

For companies that neither Cision nor Yahoo covers. Each one is listed in
``COMPANY_PAGES`` by hand, after a look at its pages and robots.txt. Only the
date, title and link are taken from a page; no class names are relied on, just
that a release has a date, then its title, and a link in a known folder.
"""
from __future__ import annotations

import logging
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, UTC
from html.parser import HTMLParser
from typing import Any

from weekly_close.news.cision import _attach_content, _classify_announcement

log = logging.getLogger(__name__)

USER_AGENT = "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"


@dataclass(frozen=True)
class CompanyPages:
    urls: tuple[str, ...]  # earlier pages win when a release is on several
    folder: str  # what the path of a release's link starts with
    link_first: bool  # the link comes before the date and title, not after
    routine: re.Pattern[str] | None = None  # titles left out


COMPANY_PAGES = {
    # The full list is drawn by a script. The front page shows the newest
    # release and the financials page all reports.
    "SECARE.ST": CompanyPages(
        urls=("https://www.swedencare.com/en", "https://www.swedencare.com/en/financials"),
        folder="/en/press/",
        link_first=False,
    ),
    # Several a week are notices of insider trades, all with the same title, and
    # of the interest on its bonds (Norwegian titles). They would push out the rest.
    "PROT.OL": CompanyPages(
        urls=("https://investor.protectorforsikring.no/press-releases",),
        folder="/pressreleases/",
        link_first=True,
        routine=re.compile(r"mandatory notification of trade|rentefastsettelse|\bny rente\b", re.IGNORECASE),
    ),
}

_TIME_OR_DASH_RE = re.compile(r"[-–—]|\d{1,2}:\d{2}")


class _Tokens(HTMLParser):
    """A page as a flat list of ("text", ...) and ("link", ...)."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[tuple[str, str]] = []
        self._skipping = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skipping = True
        elif tag == "a":
            self.found.append(("link", dict(attrs).get("href") or ""))

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skipping = False

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if text and not self._skipping:
            self.found.append(("text", text))


def _day(text: str) -> datetime | None:
    """"December 16, 2026" as a date; None for any other text."""
    try:
        return datetime.strptime(text, "%B %d, %Y").replace(tzinfo=UTC)
    except ValueError:
        return None


def releases_from(page: str, url: str, pages: CompanyPages) -> list[dict[str, Any]]:
    """The releases on one page, in the page's order."""
    parser = _Tokens()
    parser.feed(page)
    tokens = parser.found
    dates = [n for n, (kind, value) in enumerate(tokens) if kind == "text" and _day(value)]
    releases = []
    for here, before, after in zip(dates, [-1, *dates], [*dates[1:], len(tokens)], strict=False):
        around = tokens[before + 1 : here][::-1] if pages.link_first else tokens[here + 1 : after]
        link = next((v for kind, v in around if kind == "link" and _path(url, v).startswith(pages.folder)), None)
        title = next(
            (v for kind, v in tokens[here + 1 : after] if kind == "text" and not _TIME_OR_DASH_RE.fullmatch(v)), None
        )
        day = _day(tokens[here][1])
        if not link or not title or not day:
            continue
        releases.append({
            "title": title,
            "link": urllib.parse.urljoin(url, link),
            "pubDate": day.isoformat(),
            "description": None,
            "type": _classify_announcement(title, day.isoformat()),
        })
    return releases


def _path(url: str, link: str) -> str:
    """The link's path when it stays on the same site, else nothing."""
    target = urllib.parse.urlsplit(urllib.parse.urljoin(url, link))
    return target.path if target.netloc == urllib.parse.urlsplit(url).netloc else ""


def _get(url: str, timeout: int) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def fetch_company_page_releases(
    ticker: str, max_items: int = 5, timeout: int = 15, fetch_content: bool = False
) -> list[dict[str, Any]]:
    """Recent releases from the company's own pages, newest first; empty for companies not listed here.

    With ``fetch_content`` each one gets its text, at one or more requests each.
    """
    pages = COMPANY_PAGES.get(ticker.strip().upper())
    if pages is None:
        return []
    found: dict[str, dict[str, Any]] = {}
    for url in pages.urls:
        try:
            releases = releases_from(_get(url, timeout), url, pages)
        except Exception as exc:  # network errors, HTTP errors, timeouts
            log.warning("%s: company page unavailable (%s): %r", ticker, url, exc)
            continue
        if not releases:
            # A redesign would otherwise look like a company with nothing to say.
            log.warning("%s: no press releases found on %s; the page may have changed", ticker, url)
        for release in releases:
            if not (pages.routine and pages.routine.search(release["title"])):
                found.setdefault(release["link"], release)
    # Some releases are sent twice, a few minutes apart.
    once = {(release["title"].casefold(), release["pubDate"]): release for release in reversed(found.values())}
    newest = sorted(once.values(), key=lambda release: release["pubDate"], reverse=True)[:max_items]
    if fetch_content:
        for release in newest:
            _attach_content(release, timeout)
    return newest
