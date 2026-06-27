from __future__ import annotations
import yfinance as yf
from typing import List, Dict

# Minimal news fetcher using yfinance and fallback to ticker.news when available.
# For richer news (insider trades, fund flows) we will later add Finnhub/Avanza scraping.


def fetch_ticker_news(ticker_symbol: str, max_items: int = 5) -> List[Dict[str, str]]:
    ticker = yf.Ticker(ticker_symbol)
    news_items = []
    # yfinance Ticker has attribute 'news' in newer versions
    try:
        news = getattr(ticker, "news", None)
        if news:
            for item in news[:max_items]:
                news_items.append({
                    "title": item.get("title"),
                    "publisher": item.get("publisher"),
                    "link": item.get("link"),
                    "providerPublishTime": item.get("providerPublishTime"),
                })
    except Exception:
        pass

    # Fallback: try ticker.get_news() if available
    if not news_items:
        try:
            news2 = ticker.get_news() if hasattr(ticker, "get_news") else None
            if news2:
                for item in news2[:max_items]:
                    news_items.append({
                        "title": item.get("title"),
                        "publisher": item.get("publisher"),
                        "link": item.get("link"),
                        "providerPublishTime": item.get("providerPublishTime"),
                    })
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
