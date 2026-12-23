"""Insider purchases in Norway, Denmark and Finland, from the exchanges' free company news.

There is no register to export as in Sweden (``fi_registers.py``), but every
trade is published as an announcement: on Oslo Børs' NewsWeb, and in Nasdaq's
company news for Copenhagen and Helsinki. For a stock on one of them this
lists the exchange's announcements of managers' transactions, once per run,
and reads the ones from that company (``insider_notices.py``). Danish
companies often attach the form as a PDF instead (``insider_forms.py``).

Nothing here raises: a source that does not answer gives ``None`` and is
listed in ``failed``, so that unknown never looks like no purchases.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from functools import partial
from html import unescape

from weekly_close.fi_registers import (
    INSIDER_WINDOW_DAYS,
    USER_AGENT,
    Purchase,
    drop_joint_purchases,
    issuer_key,
    person_key,
)
from weekly_close.insider_forms import read_forms
from weekly_close.insider_notices import (
    FormTrade,
    Notice,
    looks_norwegian,
    only_attached,
    only_sales,
    purchases_from_forms,
    purchases_from_notice,
)

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30
ATTEMPTS = 3

NEWSWEB = "https://api3.oslo.oslobors.no/v1/newsreader"
NEWSWEB_PAGE = "https://newsweb.oslobors.no/message"
NEWSWEB_MANAGERS = 1102  # NewsWeb's category number for managers' transactions
NASDAQ = "https://api.news.eu.nasdaq.com/news/query.action"
NASDAQ_MANAGERS = "Managers' Transactions"
NASDAQ_LISTS = ("NordicMainMarkets", "NordicFirstNorth")
NASDAQ_PAGE = 200
NASDAQ_MAX_PAGES = 10


@dataclass(frozen=True)
class Exchange:
    name: str  # as shown under the purchases
    currency: str
    source: str  # how the ids of its announcements begin
    city: str = ""  # in Nasdaq's name of the market


# By the end of Yahoo's ticker.
EXCHANGES = {
    ".OL": Exchange("Oslo Børs", "NOK", "newsweb-"),
    ".CO": Exchange("Nasdaq Copenhagen", "DKK", "nasdaq-", "Copenhagen"),
    ".HE": Exchange("Nasdaq Helsinki", "EUR", "nasdaq-", "Helsinki"),
}


def exchange_of(ticker: str) -> Exchange | None:
    """The Nordic exchange outside Sweden that a Yahoo ticker belongs to."""
    return EXCHANGES.get(ticker.strip().upper()[-3:])


@dataclass(frozen=True)
class Announcement:
    """One announcement of managers' transactions, before its text is fetched."""

    id: str
    company: str
    symbol: str  # the exchange's code; only NewsWeb has it
    published: str  # ISO date
    title: str
    url: str  # where its text is fetched
    forms: tuple[str, ...] = ()  # the PDFs attached to it; only from Nasdaq

    @property
    def link(self) -> str:
        """The page to read it on."""
        return f"{NEWSWEB_PAGE}/{self.id.removeprefix('newsweb-')}" if self.id.startswith("newsweb-") else self.url


def _get(url: str) -> bytes | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return response.read()
        except Exception as exc:  # network errors, HTTP errors, timeouts
            if attempt == ATTEMPTS - 1:
                log.warning("insider announcements request failed (%s): %r", urllib.parse.urlsplit(url).netloc, exc)
    return None


def _json(url: str):
    data = _get(url)
    try:
        return None if data is None else json.loads(data)
    except ValueError as exc:
        log.warning("could not read insider announcements: %r", exc)
        return None


def list_newsweb(first: date, last: date) -> list[Announcement] | None:
    """Oslo Børs' announcements of managers' transactions; those later corrected are left out."""
    query = urllib.parse.urlencode({"category": NEWSWEB_MANAGERS, "fromDate": first, "toDate": last})
    answer = _json(f"{NEWSWEB}/list?{query}")
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
        return None
    if data.get("overflow") and first < last:  # cut short: ask for each half
        middle = first + (last - first) // 2
        halves = [list_newsweb(first, middle), list_newsweb(middle + timedelta(days=1), last)]
        return None if None in halves else [item for half in halves for item in half or []]
    return [
        Announcement(
            id=f"newsweb-{m['messageId']}", company=str(m.get("issuerName") or ""), symbol=str(m.get("issuerSign") or ""),
            published=str(m.get("publishedTime") or "")[:10], title=str(m.get("title") or ""),
            url=f"{NEWSWEB}/message?messageId={m['messageId']}",
        )
        for m in data["messages"]
        if isinstance(m, dict) and m.get("messageId") and not m.get("correctedByMessageId")
    ]


def _pdfs(attachments) -> tuple[str, ...]:
    """The addresses of the PDFs among an announcement's attachments."""
    return tuple(
        str(a["attachmentUrl"]) for a in (attachments if isinstance(attachments, list) else [])
        if isinstance(a, dict) and a.get("mimetype") == "application/pdf" and a.get("attachmentUrl")
    )


def list_nasdaq(first: date, last: date, city: str) -> list[Announcement] | None:
    """Nasdaq's announcements of managers' transactions in one city, in English where there is a choice."""

    def stamp(day: date) -> int:
        return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)

    found: list[Announcement] = []
    for name in NASDAQ_LISTS:
        for page in range(NASDAQ_MAX_PAGES):
            query = urllib.parse.urlencode({
                "type": "json", "showAttachments": "true", "showCnsSpecific": "true", "showCompany": "true",
                "countResults": "false", "globalGroup": "exchangeNotice", "globalName": name, "displayLanguage": "en",
                "timeZone": "CET", "dateMask": "yyyy-MM-dd HH:mm:ss", "cnscategory": NASDAQ_MANAGERS,
                "fromDate": stamp(first), "toDate": stamp(last + timedelta(days=1)), "dir": "DESC",
                "limit": NASDAQ_PAGE, "start": page * NASDAQ_PAGE,
            })
            answer = _json(f"{NASDAQ}?{query}")
            results = answer.get("results") if isinstance(answer, dict) else None
            items = results.get("item") if isinstance(results, dict) else None
            if not isinstance(items, list):
                return None
            for m in items:
                if not isinstance(m, dict) or city not in str(m.get("market")) or not m.get("messageUrl"):
                    continue
                if m.get("language") != "en" and "en" in (m.get("languages") or []):
                    continue
                found.append(Announcement(
                    id=f"nasdaq-{m.get('disclosureId')}", company=str(m.get("company") or ""), symbol="",
                    published=str(m.get("published") or "")[:10], title=str(m.get("headline") or ""), url=str(m["messageUrl"]),
                    forms=_pdfs(m.get("attachment")),
                ))
            if len(items) < NASDAQ_PAGE:
                break
    return found


def page_text(page: str) -> str:
    """The visible text of an HTML page, one line per block."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", "", page)
    page = re.sub(r"(?i)<br\s*/?>|</(?:p|tr|div|li|td|h\d)>", "\n", page)
    lines = (" ".join(line.split()) for line in unescape(re.sub(r"<[^>]+>", " ", page)).split("\n"))
    return "\n".join(line for line in lines if line)


def nasdaq_body(text: str) -> str:
    """The announcement itself, without the page around it."""
    return text.split(f"{NASDAQ_MANAGERS}\n", 1)[-1].split("\nCompany News\nSubscribe")[0]


def _text(announcement: Announcement) -> str | None:
    if announcement.id.startswith("newsweb"):
        answer = _json(announcement.url)
        try:
            return str(answer["data"]["message"].get("body") or "")
        except (TypeError, KeyError, AttributeError):
            return None
    data = _get(announcement.url)
    return None if data is None else nasdaq_body(page_text(data.decode("utf-8", errors="replace")))


def _attached_trades(announcement: Announcement) -> list[FormTrade] | None:
    """The trades in the forms attached to an announcement; None when one of them could not be fetched."""
    trades: list[FormTrade] = []
    for url in announcement.forms:
        data = _get(url)
        if data is None:
            return None
        trades += read_forms(data)
    return trades


def _without_repeats(purchases: Iterable[Purchase]) -> list[Purchase]:
    """Each purchase once: many are announced in the local language and in English, or corrected."""
    kept: dict[tuple, Purchase] = {}
    for p in purchases:
        kept.setdefault((person_key(p.person), p.trade_date, p.shares, p.price), p)
    return list(kept.values())


class NordicInsiders:
    """One run's announcements, fetched when the first stock of an exchange asks for them."""

    def __init__(self, today: date, days: int = INSIDER_WINDOW_DAYS) -> None:
        self.today = today
        self.first = today - timedelta(days=days - 1)
        self.failed: set[str] = set()  # names of exchanges that did not answer
        self.unread: dict[str, list[Announcement]] = {}  # ticker -> its announcements that only a person can read
        self._lists: dict[str, list[Announcement] | None] = {}
        self._lock = threading.Lock()

    @staticmethod
    def covers(ticker: str) -> bool:
        return exchange_of(ticker) is not None

    def announcements(self, exchange: Exchange) -> list[Announcement] | None:
        """The exchange's announcements in the window, newest first; None when it did not answer."""
        with self._lock:
            if exchange.name not in self._lists:
                self._lists[exchange.name] = self._guard(
                    exchange,
                    lambda: list_nasdaq(self.first, self.today, exchange.city)
                    if exchange.city else list_newsweb(self.first, self.today),
                )
            return self._lists[exchange.name]

    def _guard[T](self, exchange: Exchange, fetch: Callable[[], T | None]) -> T | None:
        try:
            answer = fetch()
        except Exception as exc:  # an answer in an unexpected shape
            log.warning("could not read insider announcements from %s: %r", exchange.name, exc)
            answer = None
        if answer is None:
            self.failed.add(exchange.name)
        return answer

    def purchases(self, ticker: str, names: Iterable[str | None]) -> list[Purchase] | None:
        """The company's insider purchases in the window; None when they could not be checked.

        One per line of an announcement: ``insider_buying`` settles the prices
        first and then adds up each insider's day.
        """
        exchange = exchange_of(ticker)
        listed = self.announcements(exchange) if exchange else None
        if exchange is None or listed is None:
            return None
        symbol = ticker.strip().upper()[:-3].replace("-", "")
        keys = {key for name in names if (key := issuer_key(name))}
        found: list[Purchase] = []
        for item in listed:
            if not (item.symbol.upper() == symbol if item.symbol else issuer_key(item.company) in keys):
                continue
            text = self._guard(exchange, partial(_text, item))
            if text is None:
                return None
            notice = Notice(
                item.company, item.published, item.title, text, "no" if looks_norwegian(text) else "en", exchange.currency
            )
            bought: list[Purchase] = []
            missed = True
            trades: list[FormTrade] | None = []
            if item.forms:  # the forms first: they are exact, and say when a purchase only moved shares
                trades = self._guard(exchange, partial(_attached_trades, item))
                if trades is None:
                    return None
                bought, missed = purchases_from_forms(notice, trades)
            if missed and not bought:
                bought = purchases_from_notice(notice)
            if missed and not bought and (only_attached(text) or trades) and not only_sales(text):
                self.unread.setdefault(ticker, []).append(item)
            found += [replace(p, source_id=item.id) for p in bought]
        return drop_joint_purchases(_without_repeats(found))
