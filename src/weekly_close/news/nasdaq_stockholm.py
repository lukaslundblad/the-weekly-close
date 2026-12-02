"""Nasdaq Stockholm announcements fetcher

Utilities to fetch press releases, earnings announcements, insider notices,
and corporate actions for companies listed on Nasdaq Stockholm.

This module uses public web endpoints and simple HTTP requests; no API key is
required. Results may vary if the upstream Nasdaq endpoints change.

Public functions:
- `fetch_company_announcements(company_name, isin=None, max_items=10, timeout=8)`
"""

import urllib.request
import json
from typing import Any, Dict, List, Optional
import re
from datetime import datetime

_USER_AGENT = "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"


def _parse_iso_date(text: Optional[str]) -> Optional[str]:
    """Parse an ISO 8601 date string or a common Swedish date format to ISO.

    Tries strict ISO parsing first, then a simple YYYY-MM-DD fallback. Returns
    the original string when parsing fails.
    """
    if not text:
        return None
    text = text.strip()
    # Try ISO format first
    if "T" in text:
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt.isoformat()
        except Exception:
            pass
    # Try Swedish date format (YYYY-MM-DD)
    try:
        dt = datetime.strptime(text, "%Y-%m-%d")
        return dt.isoformat()
    except Exception:
        pass
    return text


def search_isins_by_name(company_name: str, timeout: int = 8) -> List[Dict[str, str]]:
    """Search for ISIN codes by company name on Nasdaq Stockholm.
    
    Returns list of dicts with keys: 'isin', 'name', 'symbol'
    """
    if not company_name:
        return []
    
    results: List[Dict[str, str]] = []
    
    # Try common Swedish ticker candidates
    candidates = [
        company_name,
        company_name.upper(),
        f"{company_name.upper()}.ST",
    ]
    
    for symbol in candidates:
        try:
            info_url = f"https://api.nasdaq.com/api/quote/{symbol}/info"
            headers = {"User-Agent": _USER_AGENT}
            req = urllib.request.Request(info_url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                if 'data' in data:
                    stock_info = data['data']
                    if 'isin' in stock_info or 'securityCode' in stock_info:
                        results.append({
                            'isin': stock_info.get('isin') or stock_info.get('securityCode', ''),
                            'name': stock_info.get('companyName', company_name),
                            'symbol': symbol,
                        })
                        if results:
                            return results
        except Exception:
            continue
    
    return results


def fetch_company_announcements(
    company_name: str,
    isin: Optional[str] = None,
    max_items: int = 10,
    timeout: int = 8
) -> List[Dict[str, Any]]:
    """Fetch recent announcements for a company from Nasdaq's public endpoints.

    The function attempts to retrieve press releases, earnings, insider
    notices and corporate actions. Returned items are dictionaries with keys
    `title`, `link`, `pubDate`, `description`, and `type` (category).
    """
    if not company_name and not isin:
        return []
    
    results: List[Dict[str, Any]] = []
    
    # Strategy 1: Try Nasdaq API for company news
    items = _fetch_nasdaq_news(company_name, max_items=max_items, timeout=timeout)
    if items:
        return items[:max_items]
    
    # If no results, return empty (Nasdaq web scraping is unreliable)
    return results


def _fetch_by_isin(isin: str, max_items: int = 10, timeout: int = 8) -> List[Dict[str, Any]]:
    """Fetch announcements using an ISIN code (placeholder).

    This is a stub kept for future improvement. Currently Nasdaq endpoints for
    ISIN-based retrieval are not implemented here.
    """
    return []  # Placeholder


def _fetch_nasdaq_news(company_name: str, max_items: int = 10, timeout: int = 8) -> List[Dict[str, Any]]:
    """Fetch news/announcements for a company from Nasdaq."""
    results: List[Dict[str, Any]] = []
    
    candidates = [company_name, company_name.upper(), f"{company_name.upper()}.ST"]
    
    for ticker in candidates:
        try:
            url = f"https://api.nasdaq.com/api/company/{ticker}/news"
            headers = {"User-Agent": _USER_AGENT}
            req = urllib.request.Request(url, headers=headers)
            
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                
                if 'data' not in data or 'rows' not in data['data']:
                    continue
                
                rows = data['data']['rows']
                for row in rows[:max_items]:
                    title = row.get('title', '')
                    link = row.get('url', '')
                    pub_date = row.get('date', '')
                    desc = row.get('summary', '') or title
                    
                    if not title or not link:
                        continue
                    
                    ann_type = _classify_announcement(title)
                    
                    results.append({
                        'title': title,
                        'link': link,
                        'pubDate': _parse_iso_date(pub_date),
                        'description': desc,
                        'type': ann_type,
                    })
                
                if results:
                    return results
        except Exception:
            continue
    
    return results


def _parse_announcements_html(content: str, max_items: int = 10) -> List[Dict[str, Any]]:
    """Parse announcements from HTML (placeholder)."""
    return []


def _classify_announcement(title: str) -> str:
    """Classify announcement by type using keyword matching.

    English terms are the primary detection tokens; Swedish synonyms are
    preserved for backward compatibility with older press releases.
    """
    title_lower = title.lower()
    EARNINGS_KEYWORDS = ['earnings', 'results', 'result', 'rapport', 'q1', 'q2', 'q3', 'q4']
    INSIDER_KEYWORDS = ['insider', 'trading', 'buy', 'sell', 'köp', 'försälj']
    CORPACTION_KEYWORDS = ['dividend', 'dividends', 'utdelning', 'utdelningar', 'buyback', 'share buyback', 'återköp', 'split']
    PRESS_KEYWORDS = ['press', 'release', 'pressmeddelande', 'pm']

    if any(kw in title_lower for kw in EARNINGS_KEYWORDS):
        return 'Earnings'
    if any(kw in title_lower for kw in INSIDER_KEYWORDS):
        return 'Insider'
    if any(kw in title_lower for kw in CORPACTION_KEYWORDS):
        return 'CorporateAction'
    if any(kw in title_lower for kw in PRESS_KEYWORDS):
        return 'Press'
    return 'News'


def _dedupe_announcements(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove duplicates by link/pubDate."""
    seen = set()
    out: List[Dict[str, Any]] = []
    for it in items:
        link = (it.get('link') or '').strip()
        pub = it.get('pubDate') or ''
        key = (link, pub)
        if not link:
            key = (it.get('title') or '', pub)
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


if __name__ == '__main__':
    # Small manual demo
    samples = fetch_company_announcements('Volvo', max_items=5)
    for i, it in enumerate(samples[:5], 1):
        print(f"{i}. [{it.get('type')}] {it.get('pubDate')} - {it.get('title')}")
        print(f"   {it.get('link')}\n")
