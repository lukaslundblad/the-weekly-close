"""News package exports.

This module intentionally avoids importing the heavier `news_fetcher` at package
import time so lightweight tools like `news.news_miner` can be imported in
environments without `yfinance` installed. Import `news.news_fetcher` directly
when you need the yfinance-backed functions.
"""

from .news_miner import fetch_company_press_releases
from .news_miner import fetch_article_text
from .nasdaq_stockholm_fetcher import fetch_company_announcements as fetch_nasdaq_stockholm_announcements
from .nasdaq_stockholm_fetcher import search_isins_by_name

__all__ = [
    "fetch_company_press_releases",
    "fetch_article_text",
    "fetch_nasdaq_stockholm_announcements",
    "search_isins_by_name",
]
