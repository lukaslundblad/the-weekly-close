"""Company data from yfinance: news, ownership, profile, insiders, analysts, calendar.

Every helper goes through ``weekly_close.yahoo``, so within a report run each
stock has one ``yf.Ticker`` and its ``.info`` is fetched only once.
"""
from __future__ import annotations

from datetime import datetime, timedelta, UTC
from typing import Any

from weekly_close import yahoo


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


def _coerce_records(data: Any, max_items: int = 5) -> list[dict[str, Any]]:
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


# "Recent news" leaves out dated items older than this. Yahoo's feed for a
# smaller Nordic stock can reach back months.
NEWS_MAX_AGE_DAYS = 30


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _from_epoch(seconds: Any) -> str | None:
    try:
        return datetime.fromtimestamp(seconds, UTC).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _news_item(item: Any) -> dict[str, str] | None:
    """Title, publisher, link and publish time from one yfinance news item.

    yfinance nests the article under ``content`` (``provider.displayName``,
    ``canonicalUrl.url``); older versions had ``title``, ``publisher`` and
    ``link`` at the top level. Both are read.
    """
    if not isinstance(item, dict):
        return None
    nested = item.get("content")
    if not isinstance(nested, dict):
        title, publisher, link = item.get("title"), item.get("publisher"), item.get("link")
        published = _from_epoch(item.get("providerPublishTime"))
    else:
        provider = nested.get("provider")
        publisher = provider.get("displayName") if isinstance(provider, dict) else None
        urls = (nested.get("canonicalUrl"), nested.get("clickThroughUrl"))
        link = next((url["url"] for url in urls if isinstance(url, dict) and _text(url.get("url"))), None)
        title, published = nested.get("title"), nested.get("pubDate")
    if not _text(title):
        return None
    return {
        "title": _text(title),
        "publisher": _text(publisher) or "unknown",
        "link": _text(link),
        "published": _text(published),
    }


def _is_old(item: dict[str, str], now: datetime) -> bool:
    try:
        published = datetime.fromisoformat(item["published"])
    except ValueError:
        return False  # no usable date: keep it
    if published.tzinfo is None:
        published = published.replace(tzinfo=UTC)
    return now - published > timedelta(days=NEWS_MAX_AGE_DAYS)


def fetch_ticker_news(ticker_symbol: str, max_items: int = 5, now: datetime | None = None) -> list[dict[str, str]]:
    """The stock's latest news on Yahoo, newest first; empty when there is none."""
    global _news_service_down
    if _news_service_down:
        return []
    ticker = yahoo.ticker(ticker_symbol)
    # One request: in yfinance, ``Ticker.news`` is the same call as ``get_news()``,
    # so a second attempt only doubled the wait when the feed was empty.
    try:
        news = ticker.get_news() if hasattr(ticker, "get_news") else getattr(ticker, "news", None)
    except Exception as exc:
        if _is_service_down(exc):
            _news_service_down = True
        return []

    now = now or datetime.now(UTC)
    items = [item for item in map(_news_item, news or []) if item and not _is_old(item, now)]
    return items[:max_items]


def fetch_basic_ownership_info(ticker_symbol: str) -> dict[str, str]:
    info = yahoo.info(ticker_symbol)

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


def fetch_company_snapshot(ticker_symbol: str) -> dict[str, Any]:
    info = yahoo.info(ticker_symbol)
    # Without a name a stock can't be matched to Finansinspektionen's registers.
    named = info if info.get("longName") or info.get("shortName") else yahoo.chart_info(ticker_symbol)

    return {
        "name": named.get("longName") or named.get("shortName"),
        "sector": info.get("sector") or "N/A",
        "industry": info.get("industry") or "N/A",
        "long_business_summary": info.get("longBusinessSummary") or "N/A",
        "website": info.get("website") or "N/A",
        "country": info.get("country") or "N/A",
        "city": info.get("city") or "N/A",
        "full_time_employees": info.get("fullTimeEmployees") or "N/A",
    }


def fetch_insider_transactions(ticker_symbol: str, max_items: int = 5) -> list[dict[str, Any]]:
    ticker = yahoo.ticker(ticker_symbol)
    try:
        data = getattr(ticker, "insider_transactions", None)
        if data is None and hasattr(ticker, "get_insider_transactions"):
            data = ticker.get_insider_transactions()
    except Exception:
        data = None
    return _coerce_records(data, max_items=max_items)


def fetch_analyst_recommendations(ticker_symbol: str, max_items: int = 5) -> list[dict[str, Any]]:
    ticker = yahoo.ticker(ticker_symbol)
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


def fetch_earnings_calendar(ticker_symbol: str, max_items: int = 5) -> list[dict[str, Any]]:
    ticker = yahoo.ticker(ticker_symbol)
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
