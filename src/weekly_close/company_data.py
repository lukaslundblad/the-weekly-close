from __future__ import annotations
import yfinance as yf
from typing import Any, Dict, List

"""Minimal news fetcher utilities.

Provides small helpers built on top of `yfinance` to retrieve recent news
items, basic ownership info, company snapshots, insider transactions,
analyst recommendations and earnings calendar entries. This is intentionally
lightweight — richer data sources (Finnhub, Avanza) can be integrated later
if needed.
"""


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


# Set when Yahoo reports its news service as down, so the rest of the run
# doesn't wait on it once per stock.
_news_service_down = False


def _is_service_down(error: Exception) -> bool:
    return "down" in str(error).lower()


def fetch_ticker_news(ticker_symbol: str, max_items: int = 5) -> List[Dict[str, str]]:
    global _news_service_down
    if _news_service_down:
        return []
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

    # One request: in yfinance, ``Ticker.news`` is the same call as ``get_news()``,
    # so a second attempt only doubled the wait when the feed was empty.
    try:
        news = ticker.get_news() if hasattr(ticker, "get_news") else getattr(ticker, "news", None)
        if news:
            add_items(news)
    except Exception as exc:
        if _is_service_down(exc):
            _news_service_down = True

    return news_items


def fetch_basic_ownership_info(ticker_symbol: str) -> Dict[str, str]:
    ticker = yf.Ticker(ticker_symbol)
    try:
        info = ticker.info
    except Exception:
        info = {}

    # yfinance info may contain majorHolders or majorHoldersBreakdown in different shapes.
    major_raw = info.get("majorHolders") or info.get("majorHoldersBreakdown") or info.get("majorHoldersRaw")

    def _format_major(major):
        if major is None:
            return "N/A"
        # Already a readable string
        if isinstance(major, str):
            return major if major.strip() else "N/A"
        # List/tuple of tuples or strings
        if isinstance(major, (list, tuple)):
            parts = []
            for item in major:
                if isinstance(item, (list, tuple)):
                    # e.g. ("Holder", "12.3%") or ("Holder", 0.123)
                    try:
                        name = str(item[0])
                        pct = item[1]
                        parts.append(f"{name} ({pct})")
                    except Exception:
                        parts.append(str(item))
                else:
                    parts.append(str(item))
            return ", ".join(parts) if parts else "N/A"
        # Dict: join key/value pairs
        if isinstance(major, dict):
            try:
                parts = [f"{k}: {v}" for k, v in major.items()]
                return ", ".join(parts) if parts else "N/A"
            except Exception:
                return str(major)

        # Fallback to string conversion
        return str(major)

    major_holders = _format_major(major_raw)

    return {
        "major_holders": major_holders,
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
        "name": info.get("longName") or info.get("shortName"),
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


def _format_calendar_value(value: Any) -> Any:
    """Dates become ISO strings; a list of dates (a date range) is joined."""
    if isinstance(value, (list, tuple)):
        parts = [_format_calendar_value(item) for item in value]
        return " – ".join(str(part) for part in parts if part is not None) or None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return _clean_value(value)


def fetch_earnings_calendar(ticker_symbol: str, max_items: int = 5) -> List[Dict[str, Any]]:
    ticker = yf.Ticker(ticker_symbol)
    try:
        data = getattr(ticker, "calendar", None)
        if data is None and hasattr(ticker, "get_calendar"):
            data = ticker.get_calendar()
    except Exception:
        data = None
    # Current yfinance returns one dict, e.g. {"Earnings Date": [date], "Earnings
    # Average": 2.34, ...}; older versions returned a DataFrame.
    if isinstance(data, dict):
        record = {str(key): _format_calendar_value(value) for key, value in data.items()}
        return [record] if record else []
    return _coerce_records(data, max_items=max_items)
