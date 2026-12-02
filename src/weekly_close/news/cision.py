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

import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from datetime import datetime
from email.utils import parsedate_to_datetime
import re


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[\s\S]*?</\1>", re.IGNORECASE)


def _parse_date(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        return dt.isoformat()
    except Exception:
        # fallback: try trimming and return raw
        return text.strip()


def fetch_rss(url: str, timeout: int = 10) -> List[Dict[str, Any]]:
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

    items: List[Dict[str, Any]] = []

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


_CISION_SEARCH_PATTERNS = [
    # These are generic candidate patterns. They may require adjustment depending on Cision's current site.
    'https://news.cision.com/search?q={query}&format=rss',
    'https://news.cision.com/rss/search/?q={query}',
    'https://news.cision.com/{query}/rss',
]


def _try_cision_search(query: str, max_items: int = 10, timeout: int = 8) -> List[Dict[str, Any]]:
    encoded = urllib.parse.quote_plus(query)
    for pattern in _CISION_SEARCH_PATTERNS:
        url = pattern.format(query=encoded)
        items = fetch_rss(url, timeout=timeout)
        if items:
            return items[:max_items]
    return []


def _dedupe_by_link_pubdate(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove duplicate items within a single run by `link` and `pubDate`.

    Preserves original order and prefers the first occurrence.
    """
    seen = set()
    out: List[Dict[str, Any]] = []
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


def _is_financial_report(title: Optional[str]) -> bool:
    """Detect whether a Cision announcement title refers to a financial report.

    Detect whether an announcement title refers to a financial report.

    The detection looks for a mix of English and legacy Swedish keywords that
    commonly appear in Swedish press release titles. Swedish tokens are kept
    in the `keywords` list to preserve backward-compatible detection of older
    titles produced in Swedish.
    """
    if not title:
        return False
    title_lower = title.lower()
    keywords = [
        # Legacy Swedish keywords (kept intentionally for backward compatibility)
        'delårsrapport',
        'bokslutskommuniké',
        'årsredovisning',
        'resultat',
        'kvartalsrapport',
        'årsbokslut',
        # English equivalents to improve detection coverage
        'earnings',
        'results',
        'q1',
        'q2',
        'q3',
        'q4',
    ]
    return any(kw in title_lower for kw in keywords)


def _classify_announcement(title: Optional[str]) -> str:
    """Classify announcement type: 'FinancialReport', 'News', or 'Other'."""
    if _is_financial_report(title):
        return 'FinancialReport'
    return 'News'


def fetch_company_press_releases(company_name: str, ticker: Optional[str] = None, max_items: int = 10, timeout: int = 8) -> List[Dict[str, Any]]:
    """Try to find press releases for `company_name` (and `ticker` if provided).

    Strategy:
    1. Try direct Cision search patterns for company name
    2. If ticker provided, try ticker as a query
    3. If still nothing, return empty list (caller can fall back to other sources)
    """
    if not company_name:
        return []

    # 1. try company name
    items = _try_cision_search(company_name, max_items=max_items, timeout=timeout)
    if items:
        # runtime dedupe to avoid duplicate links/pubDates within this run
        items = _dedupe_by_link_pubdate(items)

        # classify and enrich items with extracted text (PDF or HTML) when possible
        for it in items[:max_items]:
            # Add announcement type classification
            it['type'] = _classify_announcement(it.get('title'))
            
            link = it.get('link')
            if not link:
                continue
            try:
                if _is_pdf_url(link):
                    text = fetch_pdf_text(link, timeout=max(timeout, 20))
                else:
                    text = fetch_article_text(link, timeout=timeout)
            except Exception:
                text = None
            if text:
                it['content'] = text
        return items

    # 2. try ticker
    if ticker:
        items = _try_cision_search(ticker, max_items=max_items, timeout=timeout)
        if items:
            items = _dedupe_by_link_pubdate(items)
            for it in items[:max_items]:
                # Add announcement type classification
                it['type'] = _classify_announcement(it.get('title'))
                
                link = it.get('link')
                if not link:
                    continue
                try:
                    if _is_pdf_url(link):
                        text = fetch_pdf_text(link, timeout=max(timeout, 20))
                    else:
                        text = fetch_article_text(link, timeout=timeout)
                except Exception:
                    text = None
                if text:
                    it['content'] = text
            return items

    return []


def _is_pdf_url(url: Optional[str]) -> bool:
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


def fetch_article_text(url: str, timeout: int = 8, max_chars: int = 3000) -> Optional[str]:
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


def fetch_pdf_text(url: str, timeout: int = 20, max_chars: int = 5000) -> Optional[str]:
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
