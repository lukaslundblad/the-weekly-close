"""Nasdaq Stockholm announcements fetcher

Fetches press releases, earnings, insider notices, and corporate actions
from Nasdaq Stockholm's public data sources.

Note: Uses public data only; no API key required.

Functions:
- fetch_company_announcements(company_name, isin=None, max_items=10, timeout=8)
"""

import urllib.request
import json
from typing import Any, Dict, List, Optional
import re
from datetime import datetime

_USER_AGENT = "StrattonOakbot/1.0 (+https://example.com)"


def _parse_iso_date(text: Optional[str]) -> Optional[str]:
    """Parse ISO 8601 date string or Swedish date format to ISO."""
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
    """Fetch announcements for a company from Nasdaq Stockholm.
    
    Attempts to retrieve recent announcements (press releases, earnings, 
    insider notices, corporate actions, etc).
    
    Returns list of dicts with keys:
    - 'title': announcement title
    - 'link': URL to full announcement
    - 'pubDate': ISO 8601 date string
    - 'description': short summary
    - 'type': announcement category (Earnings, Insider, CorporateAction, Press, News)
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
    """Fetch announcements using ISIN code."""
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
    """Classify announcement by type based on title keywords."""
    title_lower = title.lower()
    
    if any(kw in title_lower for kw in ['earnings', 'results', 'result', 'rapport', 'q1', 'q2', 'q3', 'q4']):
        return 'Earnings'
    elif any(kw in title_lower for kw in ['insider', 'trading', 'köp', 'försälj']):
        return 'Insider'
    elif any(kw in title_lower for kw in ['dividend', 'utdelning', 'utdelningar', 'buyback', 'återköp', 'split']):
        return 'CorporateAction'
    elif any(kw in title_lower for kw in ['press', 'release', 'pressmeddelande', 'pm']):
        return 'Press'
    else:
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
