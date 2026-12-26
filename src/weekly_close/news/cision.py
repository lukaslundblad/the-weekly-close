"""Cision RSS news miner

Lightweight, dependency-free RSS fetcher with simple heuristics to search Cision
endpoints for a company name or ticker. Uses only `urllib` and
`xml.etree.ElementTree` so it can be used in environments with minimal deps.

Exports:
- `fetch_rss(url, timeout=10)`
- `fetch_company_press_releases(company_name, ticker=None, max_items=10, timeout=8)`

Notes:
- Cision's search and RSS endpoints change over time; this module tries a
    small set of candidate URL patterns and returns the first usable RSS feed.
    If you have a company-specific feed URL, pass it directly to
    `fetch_rss` for best results.
"""
from __future__ import annotations

import html as html_lib
import urllib.request
import urllib.parse
from datetime import date
import xml.etree.ElementTree as ET
from typing import Any
from email.utils import parsedate_to_datetime
import re
import unicodedata

from weekly_close.news.buybacks import merge_buyback_notices


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[\s\S]*?</\1>", re.IGNORECASE)


def _parse_date(text: str | None) -> str | None:
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        return dt.isoformat()
    except Exception:
        # fallback: try trimming and return raw
        return text.strip()


def fetch_rss(url: str, timeout: int = 10) -> list[dict[str, Any]]:
    """Fetch and parse RSS/Atom from `url`. Returns list of items with keys:
    `title`, `link`, `pubDate`, `description`.
    """
    headers = {"User-Agent": "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content = resp.read()
    except Exception:
        return []

    try:
        root = ET.fromstring(content)
    except Exception:
        return []

    items: list[dict[str, Any]] = []

    # RSS: <channel><item>...</item></channel>
    for item in root.findall('.//item'):
        title = item.findtext('title')
        link = item.findtext('link')
        pub = item.findtext('pubDate') or item.findtext('published')
        desc = item.findtext('description') or item.findtext('summary')
        items.append({
            'title': title.strip() if title else None,
            'link': link.strip() if link else None,
            'pubDate': _parse_date(pub),
            'description': desc.strip() if desc else None,
        })

    # Atom: <entry>...</entry>
    if not items:
        for entry in root.findall('.//{http://www.w3.org/2005/Atom}entry') + root.findall('.//entry'):
            title = entry.findtext('{http://www.w3.org/2005/Atom}title') or entry.findtext('title')
            link_el = entry.find('{http://www.w3.org/2005/Atom}link') or entry.find('link')
            link = link_el.get('href') if link_el is not None and link_el.get('href') else (link_el.text if link_el is not None else None)
            pub = entry.findtext('{http://www.w3.org/2005/Atom}published') or entry.findtext('published') or entry.findtext('updated')
            desc = entry.findtext('{http://www.w3.org/2005/Atom}summary') or entry.findtext('summary') or entry.findtext('content')
            items.append({
                'title': title.strip() if title else None,
                'link': link.strip() if link else None,
                'pubDate': _parse_date(pub),
                'description': desc.strip() if desc else None,
            })

    return items


# Cision's public RSS search. Other URL shapes tried earlier (``/search?format=rss``,
# ``/<query>/rss``) return 404, and ``/rss/<company-slug>`` returns the global
# feed for any slug, so search is the only way to find one company's releases.
_CISION_SEARCH_URL = 'https://news.cision.com/rss/search/?q={query}'


def _try_cision_search(query: str, timeout: int = 8) -> list[dict[str, Any]]:
    """All items Cision's search returns for `query` (about 24, newest first)."""
    if not query or not query.strip():
        return []
    url = _CISION_SEARCH_URL.format(query=urllib.parse.quote_plus(query.strip()))
    return fetch_rss(url, timeout=timeout)


# Words in company names and Cision issuer slugs that say nothing about which
# company it is (legal forms, share classes). Includes Nordic legal forms.
_GENERIC_NAME_TOKENS = frozenset({
    'ab', 'publ', 'asa', 'as', 'a', 's', 'oyj', 'abp', 'plc', 'inc', 'ltd', 'corp',
    'co', 'the', 'ser', 'b', 'se',
})

_ISSUER_SLUG_RE = re.compile(r'^https?://news\.cision\.com/(?:[a-z]{2}/)?([^/]+)/r/', re.IGNORECASE)


def _name_tokens(text: str | None) -> set:
    """Distinctive lower-case ASCII words of a company name or slug."""
    if not text:
        return set()
    folded = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii').lower()
    return {tok for tok in re.split(r'[^a-z0-9]+', folded) if tok and tok not in _GENERIC_NAME_TOKENS}


def _issuer_slug(link: str | None) -> str | None:
    """Issuer part of a Cision release URL: ``news.cision.com/<issuer>/r/...``."""
    if not link:
        return None
    m = _ISSUER_SLUG_RE.match(link.strip())
    return m.group(1).lower() if m else None


def company_search_name(name: str | None) -> str | None:
    """Search term for a yfinance company name: drops "(publ)" and share-class suffixes.

    "AB Volvo (publ)" -> "AB Volvo"; "Volvo Car AB ser. B" -> "Volvo Car AB".
    """
    if not name:
        return None
    cleaned = re.sub(r'\(publ\.?\)', ' ', name, flags=re.IGNORECASE)
    cleaned = re.sub(r'\bser\.?\s*[A-D]\b\.?', ' ', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' ,')
    return cleaned or None


def filter_by_issuer(items: list[dict[str, Any]], company_name: str) -> list[dict[str, Any]]:
    """Keep only the releases published by the company itself.

    Cision's search matches any release that mentions the name, so results mix
    the company's own releases with others' (partners, funds, peers). Each
    release URL names its issuer; the issuer whose slug best matches the
    company name (Jaccard similarity of distinctive words, then most releases)
    is kept. Returns an empty list when no issuer shares a word with the name,
    rather than another company's news.
    """
    wanted = _name_tokens(company_name)
    if not wanted:
        return []

    by_slug: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        slug = _issuer_slug(it.get('link'))
        if slug:
            by_slug.setdefault(slug, []).append(it)

    best_slug, best_key = None, (0.0, 0)
    for slug, slug_items in by_slug.items():
        slug_tokens = _name_tokens(slug)
        overlap = len(wanted & slug_tokens)
        if not overlap:
            continue
        key = (overlap / len(wanted | slug_tokens), len(slug_items))
        if key > best_key:
            best_slug, best_key = slug, key

    return by_slug.get(best_slug, []) if best_slug else []


def _dedupe_by_link_pubdate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicate items within a single run by `link` and `pubDate`.

    Preserves original order and prefers the first occurrence.
    """
    seen = set()
    out: list[dict[str, Any]] = []
    for it in items:
        link = (it.get('link') or '').strip()
        pub = it.get('pubDate') or ''
        key = (link, pub)
        if not link:
            # fallback to title+pubDate when link missing
            key = (it.get('title') or '', pub)
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


# Words that mark a financial report in English release titles, e.g. "Interim
# report January - September", "Nine-month report", "Volvo Group - the third
# quarter 2026", "Q3 2026: ...".
ENGLISH_REPORT_KEYWORDS = (
    'earnings',
    'results',
    'interim report',
    'year-end report',
    'annual report',
    'month report',
    'quarter',
)

# Swedish words that mark a financial report. Kept in Swedish on purpose: they
# match the Swedish-language titles that many Nordic issuers publish.
SWEDISH_REPORT_KEYWORDS = (
    'delårsrapport',
    'bokslutskommuniké',
    'årsredovisning',
    'resultat',
    'kvartalsrapport',
    'halvårsrapport',
    'årsbokslut',
)

# Titles that start like this announce a coming presentation; the report itself
# isn't out yet. The Swedish words match Swedish-language titles.
INVITATION_PREFIXES = ('invitation', 'save the date', 'inbjudan', 'välkommen till')

# The same anywhere in the title: "Securitas AB to publish the Interim Report ... on October 23, 2026" (sent nine
# days before), "Q3 report 2026 and invitation to the conference call October 22". Swedish words for Swedish titles.
_COMING_REPORT_RE = re.compile(
    r'\b(?:to|will) (?:publish|release|announce|present|host)\b|\binvitation to\b|\binbjudan till\b|\bpublicerar\b.*\bden \d',
)
# New goals are not results: "sets 2030 strategy with updated financial targets to accelerate earnings growth".
_TARGETS_RE = re.compile(r'\bfinancial targets\b|\bfinansiella mål\b')
_REPORT_WORD_RE = re.compile(r'\breport|rapport|\bresults\b|bokslut')

# "Q1".."Q4" as a word, so "Q3 2026" matches but a product name like "AQ1" does not.
_QUARTER_RE = re.compile(r'\bq[1-4]\b')


def _is_financial_report(title: str | None) -> bool:
    """True when a release title looks like a financial report (English or Swedish)."""
    if not title:
        return False
    title_lower = title.lower().strip()
    if title_lower.startswith(INVITATION_PREFIXES) or _COMING_REPORT_RE.search(title_lower):
        return False
    if _TARGETS_RE.search(title_lower) and not _REPORT_WORD_RE.search(title_lower):
        return False
    if _QUARTER_RE.search(title_lower):
        return True
    return any(kw in title_lower for kw in ENGLISH_REPORT_KEYWORDS + SWEDISH_REPORT_KEYWORDS)


_DATED_QUARTER_RE = re.compile(r'\bq([1-4])\s*(20\d\d)\b', re.IGNORECASE)


def _without_coming_quarters(title: str, published: str | None) -> str:
    """The title without quarters that had not ended when it was published.

    "Expects a significant increase in Q1 2027", published in December 2026, is
    a forecast, not a report on that quarter.
    """
    def keep(match: re.Match[str]) -> str:
        quarter, year = int(match[1]), int(match[2])
        next_quarter = date(year + quarter // 4, quarter % 4 * 3 + 1, 1)
        return match[0] if next_quarter.isoformat() <= published[:10] else ' '

    return _DATED_QUARTER_RE.sub(keep, title) if published else title


def _classify_announcement(title: str | None, published: str | None = None) -> str:
    """Classify announcement type: 'FinancialReport' or 'News'."""
    if title:
        title = _without_coming_quarters(title, published)
    if _is_financial_report(title):
        return 'FinancialReport'
    return 'News'


def _attach_content(item: dict[str, Any], timeout: int) -> None:
    """Add the release's extracted text as ``content`` when it can be fetched."""
    link = item.get('link')
    if not link or item.get('content'):
        return
    try:
        if _is_pdf_url(link):
            text = fetch_pdf_text(link, timeout=max(timeout, 20))
        else:
            text = fetch_article_text(link, timeout=timeout)
    except Exception:
        text = None
    if text:
        item['content'] = text


def fetch_company_press_releases(
    company_name: str,
    ticker: str | None = None,
    max_items: int = 10,
    timeout: int = 8,
    fetch_content: bool = True,
) -> list[dict[str, Any]]:
    """The company's own recent press releases on Cision, newest first.

    Searches Cision for `company_name` and keeps only releases from the issuer
    that matches the name (see `filter_by_issuer`). `ticker` is a last-resort
    search term; Cision rarely matches ticker symbols. Each item is classified
    (``type``) and, with `fetch_content`, gets its extracted text (``content``),
    which costs one or more requests per item. Weekly share buyback notices
    are combined into one item with a total (see `news/buybacks.py`).
    """
    if not company_name:
        return []

    items: list[dict[str, Any]] = []
    for query in (company_name, ticker):
        if not query:
            continue
        items = filter_by_issuer(_try_cision_search(query, timeout=timeout), company_name)
        if items:
            break

    items = _dedupe_by_link_pubdate(items)
    items.sort(key=lambda it: it.get('pubDate') or '', reverse=True)
    items = merge_buyback_notices(items, lambda link: fetch_article_text(link, timeout=timeout))
    items = items[:max_items]

    for it in items:
        it['type'] = _classify_announcement(it.get('title'), it.get('pubDate'))
        if fetch_content:
            _attach_content(it, timeout)
    return items


def _is_pdf_url(url: str | None) -> bool:
    """Heuristic PDF detection.

    Strategy (fast -> robust):
    1. Quick filename suffix check (cheap)
    2. HTTP HEAD request to inspect `Content-Type` and `Content-Disposition` (short timeout)
    3. If HEAD is inconclusive or blocked, request the first 1KB (`Range` header) and look
       for the PDF magic bytes (`%PDF-`).
    4. Fallback to suffix check if network checks fail.
    """
    if not url:
        return False

    # quick suffix test (ignore querystring)
    u = url.split('?', 1)[0].lower()
    if u.endswith('.pdf'):
        return True

    headers = {"User-Agent": "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"}

    # 2) Try a HEAD request to read Content-Type without downloading the body.
    try:
        req = urllib.request.Request(url, headers=headers, method='HEAD')
        with urllib.request.urlopen(req, timeout=4) as resp:
            ctype = resp.headers.get('Content-Type', '').lower()
            if 'application/pdf' in ctype:
                return True
            # Sometimes Content-Disposition contains filename.pdf
            disp = resp.headers.get('Content-Disposition', '').lower()
            if 'filename=' in disp and disp.endswith('.pdf'):
                return True
    except Exception:
        # network errors, timeouts, or servers blocking HEAD are common; fall through
        pass

    # 3) Try a small ranged GET and check for PDF magic bytes
    try:
        rh = dict(headers)
        rh['Range'] = 'bytes=0-1023'
        req = urllib.request.Request(url, headers=rh)
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = resp.read(1024)
            if isinstance(data, (bytes, bytearray)) and data.startswith(b'%PDF'):
                return True
    except Exception:
        pass

    # 4) fallback: no clear evidence of PDF
    return False


def fetch_article_text(url: str, timeout: int = 8, max_chars: int = 3000) -> str | None:
    """Fetch a web page and try to extract the article/main text.

    This is a lightweight heuristic extractor that:
    - fetches the HTML with urllib
    - removes script/style blocks
    - tries to extract content from <article> tags or common content divs
    - falls back to stripping tags and returning the first text chunk
    """
    if not url:
        return None
    headers = {"User-Agent": "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except Exception:
        return None

    try:
        html = raw.decode('utf-8')
    except Exception:
        try:
            html = raw.decode('latin-1')
        except Exception:
            html = raw.decode('utf-8', errors='ignore')

    # remove scripts/styles
    html = _SCRIPT_STYLE_RE.sub(' ', html)

    # try <article> tag
    m = re.search(r"<article[^>]*>([\s\S]*?)</article>", html, re.IGNORECASE)
    content = None
    if m:
        content = m.group(1)
    else:
        # try common container classes/ids
        for pattern in [
            r"<div[^>]+class=[\'\"][^\'\"]*(article|content|main|pressrelease)[^\'\"]*[\'\"][^>]*>([\s\S]*?)</div>",
            r"<div[^>]+id=[\'\"][^\'\"]*(article|content|main|pressrelease)[^\'\"]*[\'\"][^>]*>([\s\S]*?)</div>",
        ]:
            m = re.search(pattern, html, re.IGNORECASE)
            if m:
                # group may be 1 or 2 depending on pattern
                content = m.groups()[-1]
                break

    if not content:
        # fallback: strip all tags and take body
        body_match = re.search(r"<body[^>]*>([\s\S]*?)</body>", html, re.IGNORECASE)
        content = body_match.group(1) if body_match else html

    text = _HTML_TAG_RE.sub(' ', content)
    # collapse whitespace
    text = re.sub(r"\s+", ' ', text).strip()
    if not text:
        return None

    if len(text) > max_chars:
        return text[:max_chars].rsplit(' ', 1)[0] + '...'
    return text


# Tags that end a line of text.
_LINE_BREAK_RE = re.compile(r"</?(?:p|li|ul|ol|br|tr|div|h[1-6])\b[^>]*>", re.IGNORECASE)
# A figure with last year's in brackets, as Nordic reports write it: "MSEK 38 566 (38 521)".
_KEY_FIGURE_RE = re.compile(r"\d[^()]*\([^()]*\d[^()]*\)")
KEY_FIGURES_MAX = 10
KEY_FIGURE_MAX_CHARS = 160


def key_figures_from(page: str) -> list[str]:
    """The figures at the top of a results release, as the company writes them.

    Keeps lines with a number followed by last year's in brackets, and stops
    where the list starts over with the year to date.
    """
    article = re.search(r"<article[^>]*>([\s\S]*?)</article>", page, re.IGNORECASE)
    text = _LINE_BREAK_RE.sub("\n", _SCRIPT_STYLE_RE.sub(" ", article[1] if article else page))
    lines: list[str] = []
    labels = set()
    for raw in text.split("\n"):
        line = " ".join(html_lib.unescape(_HTML_TAG_RE.sub(" ", raw)).replace("\xad", "").split())
        line = line.lstrip("•·-–* ").rstrip("* ")
        if len(line) > KEY_FIGURE_MAX_CHARS or line.endswith(":") or not _KEY_FIGURE_RE.search(line):
            continue
        label = re.sub(r"[\d\s.,–-]", "", line.split("(")[0]).casefold()
        if label in labels:
            break
        labels.add(label)
        lines.append(line)
        if len(lines) == KEY_FIGURES_MAX:
            break
    return lines


def fetch_key_figures(url: str, timeout: int = 8) -> list[str]:
    """``key_figures_from`` for a release's page; empty when it can't be read."""
    headers = {"User-Agent": "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
            page = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return []
    return key_figures_from(page)


def fetch_pdf_text(url: str, timeout: int = 20, max_chars: int = 5000) -> str | None:
    """Download a PDF and extract its text using pdfminer.six if available.

    Returns None if extraction fails or pdfminer is not installed.
    """
    headers = {"User-Agent": "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
    except Exception:
        return None

    try:
        from io import BytesIO
        from pdfminer.high_level import extract_text
    except Exception:
        return None

    try:
        bio = BytesIO(data)
        text = extract_text(bio)
    except Exception:
        return None

    if not text:
        return None
    text = re.sub(r"\s+", ' ', text).strip()
    if len(text) > max_chars:
        return text[:max_chars].rsplit(' ', 1)[0] + '...'
    return text


if __name__ == '__main__':
    # small manual demo when run directly (no network guarantees in CI)
    samples = fetch_company_press_releases('Volvo')
    for i, it in enumerate(samples[:5], 1):
        print(i, it.get('pubDate'), it.get('title'))
