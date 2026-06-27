from __future__ import annotations
import yfinance as yf
from typing import List, Dict

# Minimal news fetcher using yfinance and fallback to ticker.news when available.
# For richer news (insider trades, fund flows) we will later add Finnhub/Avanza scraping.


def fetch_ticker_news(ticker_symbol: str, max_items: int = 5) -> List[Dict[str, str]]:
    ticker = yf.Ticker(ticker_symbol)
    news_items = []

    def add_items(items):
        for item in items[:max_items]:
            if not isinstance(item, dict):
                continue
            title = (item.get("title") or "").strip()
            if not title:
                continue
            news_items.append({
                "title": title,
                "publisher": (item.get("publisher") or "unknown").strip() or "unknown",
                "link": (item.get("link") or "").strip(),
                "providerPublishTime": item.get("providerPublishTime"),
            })

    try:
        news = getattr(ticker, "news", None)
        if news:
            add_items(news)
    except Exception:
        pass

    if not news_items:
        try:
            news2 = ticker.get_news() if hasattr(ticker, "get_news") else None
            if news2:
                add_items(news2)
        except Exception:
            pass

    return news_items


def fetch_basic_ownership_info(ticker_symbol: str) -> Dict[str, str]:
    ticker = yf.Ticker(ticker_symbol)
    try:
        info = ticker.info
    except Exception:
        info = {}

    # yfinance info may contain majorHolders or institutionalHoldings in some versions
    return {
        "major_holders": info.get("majorHolders") or info.get("majorHoldersBreakdown") or "N/A",
        "institutional_percent": info.get("heldPercentInstitutions"),
        "insider_percent": info.get("heldPercentInsiders"),
    }
