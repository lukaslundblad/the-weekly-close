"""American companies whose finance chief (CFO) bought shares in the last seven days.

The one insider signal that held up well in our test, and only in the US
(``docs/insider-research.md``). It is a short list of companies outside the
watchlist: something to look into, never a score.

Insiders report trades to the SEC on Form 4. Nothing can be searched by title
or kind of trade, so every form of the week is read, about 800 a day, at a pace
the SEC allows. That takes about ten minutes; ``start`` therefore runs it beside the
rest of the report. What was read is kept per day in ``us_filings.json`` next
to the seen-news file, so a second run the same week is quick.

The SEC only answers automated readers that name a contact. The environment
variable ``SEC_CONTACT`` holds an email address for that, and it is sent to sec.gov only. Without it
the list is left out of the report.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree

from weekly_close import yahoo
from weekly_close.fi_registers import Purchase, drop_joint_purchases
from weekly_close.market_data import fetch_stock_data
from weekly_close.report.insiders import SEK_PER_UNIT
from weekly_close.report.model import CfoPurchase, UsCfoList
from weekly_close.seen_news import state_path as seen_news_path

log = logging.getLogger(__name__)

CONTACT_VARIABLE = "SEC_CONTACT"
ARCHIVES = "https://www.sec.gov/Archives"
STATE_NAME = "us_filings.json"
STATE_VERSION = 1

WINDOW_DAYS = 7
KEEP_DAYS = 14
MAX_SHOWN = 8
WAIT_SECONDS = 1200  # from ``start``, so a slow SEC can't hold up the report for longer; busy weeks have twice the usual number of forms
REQUESTS_PER_SECOND = 7  # the SEC allows 10
WORKERS = 4
ATTEMPTS = 3
RETRY_SECONDS = 20  # the SEC turns away for a while when asked too often
MOST_UNREAD = 20  # so many forms failing means the SEC has stopped answering

# As in the test: shares traded for at least about 1 MSEK a day, bought near the market price.
MIN_TURNOVER_SEK = 1_000_000
PRICE_RANGE = (0.67, 1.5)

_FORM_LINE = re.compile(r"^4\s+(?P<company>.+?)\s{2,}(?P<cik>\d+)\s+\d{8}\s+(?P<path>edgar/data/\S+\.txt)\s*$")
_DOCUMENT = re.compile(r"<ownershipDocument>.*?</ownershipDocument>", re.DOTALL)
_SYMBOL = re.compile(r"[A-Z]{1,5}(?:-[A-Z])?")


class SecError(Exception):
    """The SEC did not answer in a usable way."""


def us_role(relation: str, title: str) -> str:
    """The insider's position in the words the Swedish register's roles were given."""
    title = title.casefold()
    if re.search(r"chief financial|\bcfo\b|principal financial", title):
        return "CFO"
    if re.search(r"chief exec|\bceo\b|principal exec", title):
        return "CEO"
    if re.search(r"\bvice chair|deputy chair", title):
        return "Vice chair"
    if "chair" in title:
        return "Chair"
    return "Senior executive" if "Officer" in relation else "Board member"


def purchases_from_form(text: str, published: str, source_id: str) -> list[Purchase]:
    """The open-market purchases in one Form 4; those under a plan set up beforehand are left out.

    ``issuer`` is the company's symbol, which is what the shares are looked up by.
    """
    match = _DOCUMENT.search(text)
    if match is None:
        return []
    form = ElementTree.fromstring(match[0])  # only the element: no document type, so no entities to expand

    def yes(path: str) -> bool:
        return (form.findtext(path) or "").strip().casefold() in ("1", "true")

    symbol = (form.findtext("issuer/issuerTradingSymbol") or "").strip().upper().replace(".", "-")
    officer, director = (yes(f"reportingOwner/reportingOwnerRelationship/{kind}") for kind in ("isOfficer", "isDirector"))
    if yes("aff10b5One") or not (officer or director) or not _SYMBOL.fullmatch(symbol):
        return []
    role = us_role("Officer" if officer else "Director", form.findtext("reportingOwner/reportingOwnerRelationship/officerTitle") or "")
    person = (form.findtext("reportingOwner/reportingOwnerId/rptOwnerName") or "").strip()
    found = []
    for trade in form.iterfind("nonDerivativeTable/nonDerivativeTransaction"):

        def value(path: str, trade=trade) -> str:
            return (trade.findtext(path) or "").strip()

        if value("transactionCoding/transactionCode") != "P" or value("transactionAmounts/transactionAcquiredDisposedCode/value") != "A":
            continue
        try:
            shares = float(value("transactionAmounts/transactionShares/value"))
            price = float(value("transactionAmounts/transactionPricePerShare/value"))
        except ValueError:
            continue
        if shares > 0 and price > 0:
            found.append(Purchase(
                issuer=symbol, person=person, role=role, published=published, trade_date=value("transactionDate/value")[:10],
                shares=shares, price=price, currency="USD",
                related=value("ownershipNature/directOrIndirectOwnership/value") == "I", source_id=source_id,
            ))
    return found


def forms_in(index: str) -> dict[str, str]:
    """Accession number -> path of every Form 4 in a day's index, which lists each under company and insider."""
    forms: dict[str, str] = {}
    for line in index.splitlines():
        if match := _FORM_LINE.match(line):
            forms.setdefault(match["path"].rsplit("/", 1)[-1].removesuffix(".txt"), match["path"])
    return forms


def filing_link(source_id: str) -> str:
    """The page about the filing; ``source_id`` is the path in the SEC's archive."""
    folder, _, name = source_id.rpartition("/")
    accession = name.removesuffix(".txt")
    return f"{ARCHIVES}/{folder}/{accession.replace('-', '')}/{accession}-index.htm"


class _Sec:
    """Fetches from sec.gov at the allowed pace, from any number of threads."""

    def __init__(self, contact: str) -> None:
        self._headers = {"User-Agent": f"The Weekly Close {contact}"}
        self._lock = threading.Lock()
        self._next = 0.0

    def get(self, path: str) -> str:
        """The page as text; ``SecError`` when it can't be had."""
        for attempt in range(ATTEMPTS):
            with self._lock:
                start = max(self._next, time.monotonic())
                self._next = start + 1 / REQUESTS_PER_SECOND
            time.sleep(max(0.0, start - time.monotonic()))
            try:
                with urllib.request.urlopen(
                    urllib.request.Request(f"{ARCHIVES}/{path}", headers=self._headers), timeout=30
                ) as answer:
                    return answer.read().decode("utf-8", errors="replace")
            except (OSError, urllib.error.HTTPError) as exc:
                reason = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
                if reason == "HTTP 404":
                    break
            if attempt < ATTEMPTS - 1:
                time.sleep(RETRY_SECONDS)
        raise SecError(f"{path}: {reason}")


@dataclass
class Filings:
    """What was read: every insider's purchases per day, and whether something is missing."""

    days: dict[str, list[Purchase]] = field(default_factory=dict)
    incomplete: bool = False


def _index_days(get: Callable[[str], str], first: date, last: date) -> dict[date, str]:
    """The days in the window that have an index, with its path; weekends and holidays have none."""
    quarters = {(day.year, (day.month + 2) // 3) for day in (first, last)}
    found = {}
    for year, quarter in sorted(quarters):
        folder = f"edgar/daily-index/{year}/QTR{quarter}"
        try:
            listing = json.loads(get(f"{folder}/index.json"))
            names = [str(item["name"]) for item in listing["directory"]["item"]]
        except SecError:
            if len(quarters) > 1 and (year, quarter) == max(quarters):
                continue  # a quarter that has just begun has no folder until its first filing day is over
            raise
        except (ValueError, KeyError, TypeError) as exc:
            raise SecError(f"{folder}: unexpected answer") from exc
        for name in names:
            if match := re.fullmatch(r"form\.(\d{4})(\d\d)(\d\d)\.idx", name):
                day = date(*map(int, match.groups()))
                if first <= day <= last:
                    found[day] = f"{folder}/{name}"
    return found


def read_filings(
    today: date,
    get: Callable[[str], str],
    known: dict[str, list[Purchase]] | None = None,
    on_day: Callable[[Filings], None] = lambda filings: None,
) -> Filings:
    """Every insider purchase filed in the window, the newest day first. Days in ``known`` are not read again.

    ``on_day`` gets what there is so far after each day that was read in full.
    """
    known = known or {}
    result = Filings()
    for day, path in sorted(_index_days(get, today - timedelta(days=WINDOW_DAYS - 1), today).items(), reverse=True):
        published = day.isoformat()
        if published in known:
            result.days[published] = known[published]
            continue
        forms = forms_in(get(path))
        unread: list[str] = []

        def read(form: str, published=published, unread=unread) -> list[Purchase]:
            if len(unread) >= MOST_UNREAD:
                return []
            try:
                return purchases_from_form(get(form), published, form)
            except (SecError, ElementTree.ParseError) as exc:
                log.debug("skipped a filing: %s", exc)
                unread.append(form)
                return []

        with ThreadPoolExecutor(WORKERS) as pool:
            purchases = [p for found in pool.map(read, forms.values()) for p in found]
        if len(unread) >= MOST_UNREAD:
            raise SecError(f"stopped answering while reading {published}")
        if unread:
            log.warning("%d of %d US insider filings of %s could not be read", len(unread), len(forms), published)
            result.incomplete = True
        result.days[published] = purchases
        if not unread:
            on_day(Filings(dict(result.days), result.incomplete))
    return result


def state_file() -> Path:
    return seen_news_path().with_name(STATE_NAME)


def load_days(path: Path) -> dict[str, list[Purchase]]:
    """Days read by an earlier run; empty when there is no usable file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != STATE_VERSION:
            return {}
        return {str(day): [Purchase(**item) for item in items] for day, items in data["days"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def save_days(path: Path, days: dict[str, list[Purchase]], today: date) -> None:
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    data = {"version": STATE_VERSION, "days": {day: [asdict(p) for p in items] for day, items in days.items() if day >= cutoff}}
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(data, indent=1) + "\n")
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def cfo_purchases(filings: Filings) -> dict[str, list[Purchase]]:
    """Symbol -> the CFO's purchases, newest first, largest sum first.

    Purchases that three or more insiders made at the same price on the same
    day are left out as elsewhere: mostly a share issue, not a choice.
    """
    by_company = defaultdict(list)
    for purchases in filings.days.values():
        for p in purchases:
            by_company[p.issuer].append(p)
    chosen = {}
    for symbol, purchases in by_company.items():
        own = [p for p in drop_joint_purchases(purchases) if p.role == "CFO"]
        if own:
            chosen[symbol] = sorted(own, key=lambda p: p.trade_date, reverse=True)
    return dict(sorted(chosen.items(), key=lambda item: -sum(p.value or 0 for p in item[1])))


def describe(symbol: str, purchases: list[Purchase]) -> CfoPurchase | None:
    """The company's line; None when Yahoo has no such share, it hardly trades, or the prices don't fit."""
    history = fetch_stock_data(symbol, 90)
    if history is None or history.empty:
        return None
    closes = history["Close"].dropna()
    turnover = float((history["Close"] * history["Volume"]).tail(60).median())
    if closes.empty or not turnover * SEK_PER_UNIT["USD"] >= MIN_TURNOVER_SEK:
        return None
    price = float(closes.iloc[-1])
    near = [p for p in purchases if p.price and PRICE_RANGE[0] < p.price / price < PRICE_RANGE[1]]
    if not near:
        return None
    shares = sum(p.shares for p in near)
    value = sum(p.value or 0.0 for p in near)
    info = yahoo.info(symbol)
    if not (info.get("longName") or info.get("shortName")):
        info = {**yahoo.chart_info(symbol), **info}
    return CfoPurchase(
        ticker=symbol, company=str(info.get("longName") or info.get("shortName") or symbol),
        business=str(info.get("industry") or ""), day=near[0].trade_date, value=value, paid=value / shares, price=price,
        link=filing_link(near[0].source_id or ""),
    )


def pick(filings: Filings, look_up: Callable[[str, list[Purchase]], CfoPurchase | None] = describe) -> UsCfoList:
    """The list as shown: the largest purchases in shares that trade enough."""
    candidates = cfo_purchases(filings)
    lines, broken = [], 0
    for symbol, purchases in candidates.items():
        try:
            line = look_up(symbol, purchases)
        except Exception as exc:
            log.warning("no prices for %s: %r", symbol, exc)
            broken += 1
            continue
        if line is not None:
            lines.append(line)
    if candidates and broken == len(candidates):
        return UsCfoList(failed=True)
    return UsCfoList(purchases=lines[:MAX_SHOWN], count=len(lines), incomplete=filings.incomplete or broken > 0)


class Reading:
    """The week's filings being read in the background."""

    def __init__(self, contact: str, today: date) -> None:
        self._filings: Filings | None = None
        self._so_far: Filings | None = None
        self._today = today
        self._started = time.monotonic()
        self._thread = threading.Thread(target=self._read, args=(contact,), daemon=True, name="us-filings")
        self._thread.start()

    def _read(self, contact: str) -> None:
        path = state_file()

        def keep(so_far: Filings) -> None:
            self._so_far = so_far
            if not so_far.incomplete:
                save_days(path, so_far.days, self._today)

        try:
            self._filings = read_filings(self._today, _Sec(contact).get, load_days(path), keep)
        except Exception as exc:
            log.warning("US insider filings could not be read: %s", exc)

    def result(self, timeout: float = WAIT_SECONDS) -> UsCfoList:
        """The list; the days that were read when time ran out or the SEC stopped answering."""
        self._thread.join(max(0.0, self._started + timeout - time.monotonic()))
        if self._filings is not None:
            return pick(self._filings)
        return UsCfoList(failed=True) if self._so_far is None else pick(replace(self._so_far, incomplete=True))


def start(today: date) -> Reading | None:
    """Begin reading the week's filings; None when no contact is set, so the list is off."""
    contact = (os.environ.get(CONTACT_VARIABLE) or "").strip()
    return Reading(contact, today) if contact else None
