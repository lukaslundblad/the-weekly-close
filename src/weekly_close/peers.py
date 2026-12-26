"""Is a stock expensive next to similar companies? The same few numbers for each, from Yahoo's ``.info``.

Which companies count as similar, first match wins:

1. the stock's own watchlist line: ``EPI-B.ST Epiroc | peers: SAND.ST, METSO.HE``
2. the list picked by hand in ``peers.toml``
3. Nordic companies in the same Yahoo industry, closest in size

Every number for the stock and its peers comes from the same Yahoo fields, so
they are calculated the same way. Forward P/E is not used: Yahoo's is off for
several Nordic shares (it gave Eltel 1,705).

One request per peer and run, plus one search for a stock in the third group.
``fetch_peers`` never raises and returns None with fewer than ``MIN_PEERS``.
"""
from __future__ import annotations

import logging
import math
import re
import tomllib
from collections.abc import Iterable
from functools import cache
from importlib import resources

import yfinance as yf

from weekly_close import yahoo
from weekly_close.fi_registers import issuer_key
from weekly_close.market_data import normalize_ticker
from weekly_close.report.insiders import SEK_PER_UNIT
from weekly_close.report.model import PeerCompany, PeerComparison

log = logging.getLogger(__name__)

MIN_PEERS = 3
MAX_PEERS = 6
INDUSTRY_PEERS = 5
NORDIC_REGIONS = ["se", "no", "dk", "fi"]
# A peer this many times larger or smaller is another kind of company.
MAX_SIZE_RATIO = 30
# Above this a P/E says that profit was close to zero, not that the share is expensive.
MAX_RATIO = 200


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _ratio(value) -> float | None:
    number = _number(value)
    return number if number is not None and 0 < number <= MAX_RATIO else None


def company_from(ticker: str, info: dict) -> PeerCompany | None:
    """The compared numbers from Yahoo's ``.info``; None without a single valuation."""
    if not isinstance(info, dict):
        return None
    price, accounts = info.get("currency"), info.get("financialCurrency")
    # Yahoo divides a value in the share's currency by a profit in the accounts'. London prices are in pence.
    same_currency = not (price and accounts) or str(price).upper() == str(accounts).upper()
    company = PeerCompany(
        ticker=ticker,
        name=re.sub(r"\s*\(publ\.?\)", "", str(info.get("longName") or info.get("shortName") or ticker)),
        pe_ratio=_ratio(info.get("trailingPE")),
        ev_to_ebitda=_ratio(info.get("enterpriseToEbitda")) if same_currency else None,
        price_to_book=_ratio(info.get("priceToBook")) if same_currency else None,
        operating_margin=_number(info.get("operatingMargins")),
        sales_growth=_number(info.get("revenueGrowth")),
        return_on_equity=_number(info.get("returnOnEquity")),
    )
    return company if company.pe_ratio or company.ev_to_ebitda or company.price_to_book else None


@cache
def _picked() -> dict[str, dict]:
    text = resources.files("weekly_close").joinpath("peers.toml").read_text(encoding="utf-8")
    return {ticker: stock for stock in tomllib.loads(text)["stock"] for ticker in stock["tickers"]}


def _size(quote: dict) -> float | None:
    """Market value in roughly converted SEK, only for finding companies of similar size."""
    value, rate = _number(quote.get("marketCap")), SEK_PER_UNIT.get(str(quote.get("currency")))
    return value * rate if value and rate else None


def industry_peers(info: dict, quotes: Iterable[dict]) -> list[str]:
    """The companies closest in size among ``quotes``, one share class each, without the stock itself."""
    own_size = _size(info)
    if own_size is None:
        return []
    own = issuer_key(info.get("longName") or info.get("shortName"))
    nearest: dict[str, tuple[float, str]] = {}
    for quote in quotes:
        company, size = issuer_key(quote.get("longName") or quote.get("shortName")), _size(quote)
        if not company or company == own or size is None or not quote.get("symbol"):
            continue
        distance = abs(math.log(size / own_size))
        if distance <= math.log(MAX_SIZE_RATIO) and distance < nearest.get(company, (math.inf, ""))[0]:
            nearest[company] = (distance, quote["symbol"])
    return [symbol for _, symbol in sorted(nearest.values())[:INDUSTRY_PEERS]]


def _same_industry(info: dict) -> list[str]:
    industry = info.get("industry")
    if not industry:
        return []
    # The search writes "Banks—Regional" where the company's own data has "Banks - Regional".
    query = yf.EquityQuery("and", [
        yf.EquityQuery("eq", ["industry", industry.replace(" - ", "\N{EM DASH}")]),
        yf.EquityQuery("is-in", ["region", *NORDIC_REGIONS]),
    ])
    answer = yf.screen(query, size=100, sortField="intradaymarketcap", sortAsc=False)
    return industry_peers(info, answer.get("quotes") or [])


def fetch_peers(ticker_symbol: str, chosen: Iterable[str] = (), kind: str | None = None) -> PeerComparison | None:
    """The stock next to similar companies; None when too few have numbers. Never raises.

    ``chosen`` are the watchlist's own peers, ``kind`` the stock's sector lens
    ("investment", "bank", ...), which decides what is worth comparing.
    """
    symbol = normalize_ticker(ticker_symbol)
    try:
        info = yahoo.info(symbol)
        own = company_from(symbol, info)
        if own is None:
            return None
        tickers = [normalize_ticker(ticker) for ticker in chosen]
        picked = _picked().get(symbol)
        if tickers:
            basis = "your own choice"
        elif picked:
            tickers, basis = picked["peers"], picked["business"]
        else:
            tickers, basis = _same_industry(info), f"Nordic companies in {info.get('industry')}"
        found = [company_from(ticker, yahoo.info(ticker)) for ticker in dict.fromkeys(tickers) if ticker != symbol]
        companies = [company for company in found if company is not None][:MAX_PEERS]
    except Exception as exc:
        log.warning("%s: similar companies unavailable: %r", ticker_symbol, exc)
        return None
    if len(companies) < MIN_PEERS:
        return None
    if kind != "investment" and str(info.get("sector")) == "Financial Services":
        kind = "financial"
    elif info.get("industry") == "Auto Manufacturers":
        kind = "cars"
    return PeerComparison(own=own, companies=companies, basis=basis, kind=kind or "")
