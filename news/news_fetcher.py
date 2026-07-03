from __future__ import annotations
import yfinance as yf
from typing import Any, Dict, List

# Minimal news fetcher using yfinance and fallback to ticker.news when available.
# For richer news (insider trades, fund flows) we will later add Finnhub/Avanza scraping.


def _clean_value(value: Any) -> Any:
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    if hasattr(value, "to_dict"):
        try:
            return value.to_dict()
        except Exception:
            pass
    return value


def _coerce_records(data: Any, max_items: int = 5) -> List[Dict[str, Any]]:
    if data is None:
        return []

    if hasattr(data, "to_dict"):
        try:
            df = data.head(max_items) if hasattr(data, "head") else data
            if hasattr(df, "iterrows"):
                records = []
                for _, row in df.iterrows():
                    record = {}
                    for key, value in row.items():
                        record[str(key)] = _clean_value(value)
                    records.append(record)
                return records
        except Exception:
            pass

    if isinstance(data, list):
        records = []
        for item in data[:max_items]:
            if isinstance(item, dict):
                records.append({str(k): _clean_value(v) for k, v in item.items()})
            else:
                records.append({"value": _clean_value(item)})
        return records

    return []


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


def fetch_company_snapshot(ticker_symbol: str) -> Dict[str, Any]:
    ticker = yf.Ticker(ticker_symbol)
    try:
        info = ticker.info
    except Exception:
        info = {}

    return {
        "sector": info.get("sector") or "N/A",
        "industry": info.get("industry") or "N/A",
        "long_business_summary": info.get("longBusinessSummary") or "N/A",
        "website": info.get("website") or "N/A",
        "country": info.get("country") or "N/A",
        "city": info.get("city") or "N/A",
        "full_time_employees": info.get("fullTimeEmployees") or "N/A",
    }


def fetch_insider_transactions(ticker_symbol: str, max_items: int = 5) -> List[Dict[str, Any]]:
    ticker = yf.Ticker(ticker_symbol)
    try:
        data = getattr(ticker, "insider_transactions", None)
        if data is None and hasattr(ticker, "get_insider_transactions"):
            data = ticker.get_insider_transactions()
    except Exception:
        data = None
    return _coerce_records(data, max_items=max_items)


def fetch_analyst_recommendations(ticker_symbol: str, max_items: int = 5) -> List[Dict[str, Any]]:
    ticker = yf.Ticker(ticker_symbol)
    try:
        data = getattr(ticker, "recommendations", None)
        if data is None and hasattr(ticker, "get_recommendations"):
            data = ticker.get_recommendations()
    except Exception:
        data = None
    return _coerce_records(data, max_items=max_items)


def fetch_earnings_calendar(ticker_symbol: str, max_items: int = 5) -> List[Dict[str, Any]]:
    ticker = yf.Ticker(ticker_symbol)
    try:
        data = getattr(ticker, "calendar", None)
        if data is None and hasattr(ticker, "get_calendar"):
            data = ticker.get_calendar()
    except Exception:
        data = None
    return _coerce_records(data, max_items=max_items)
