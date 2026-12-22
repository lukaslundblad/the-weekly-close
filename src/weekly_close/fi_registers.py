"""Insider purchases and short interest from Finansinspektionen (FI), Sweden's regulator.

Two free, public registers, both fetched once per report run for all
issuers and matched to the watchlist by company name:

- **PDMR transactions** (insynsregistret): every trade by people in leading
  positions, exported as CSV from ``marknadssok.fi.se``. Only purchases of
  shares count here, since research finds insider purchases predict returns
  and sales do not. Several insiders buying within the window is called a
  "cluster buy".
- **Net short positions** (blankningsregistret): the sum of all reported
  short positions of 0.1% or more per issuer, as an OpenDocument spreadsheet
  from ``www.fi.se``. The weekly change comes from the previous run's value,
  kept in a small JSON file next to the seen-news memory.

FI's open data terms allow reuse with attribution, so the report credits
"Finansinspektionen" next to these figures. Every function that touches the
network returns ``None`` on failure instead of raising.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import tempfile
from html import unescape
from html.parser import HTMLParser
import threading
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree

from weekly_close.seen_news import state_path as seen_news_path

if TYPE_CHECKING:
    from weekly_close.nordic_insiders import NordicInsiders

log = logging.getLogger(__name__)

USER_AGENT = "TheWeeklyClose/0.1 (+https://github.com/lukaslundblad/the-weekly-close)"
TIMEOUT_SECONDS = 30

INSIDER_EXPORT_URL = "https://marknadssok.fi.se/Publiceringsklient/sv-SE/Search/Search"
# FI's short register pages. The download link for the aggregate file is read
# from them each run, since FI has moved it more than once.
SHORT_REGISTER_PAGES = (
    "https://www.fi.se/sv/vara-register/blankningsregistret/",
    "https://www.fi.se/en/our-registers/net-short-positions/",
)
# Known addresses of the aggregate file, tried after any link found on the pages.
SHORT_AGGREGATE_URLS = (
    "https://www.fi.se/sv/vara-register/blankningsregistret/GetBlankningsregisterAggregat/",
    "https://www.fi.se/BlankningsRegister/GetBlankningsregisterAggregat",
)

# FI returns at most this many rows per export; a full answer means rows were cut.
INSIDER_EXPORT_CAP = 1000
# Purchases published in this many days are shown; a cluster is counted in the same window.
INSIDER_WINDOW_DAYS = 30
# One export covers this many days, which stays under the row cap in all but the busiest weeks.
INSIDER_CHUNK_DAYS = 10
# Exports fetched at a time: FI can take 15 seconds to answer, whatever the size.
INSIDER_WORKERS = 3
INSIDER_ATTEMPTS = 3
# Different insiders buying within the window that make a "cluster buy".
CLUSTER_MIN_PEOPLE = 2
# This many insiders paying the same price on the same day bought together, not each on their own.
JOINT_MIN_PEOPLE = 3

# Column names of FI's Swedish-language CSV export (Swedish source text, matched as is):
# publication time, issuer, person in leading position, position (role),
# closely associated person or company, nature of the transaction, instrument
# type, ISIN, transaction date, volume, price, currency, linked to a share
# programme, status.
COL_PUBLISHED = "Publiceringsdatum"
COL_ISSUER = "Emittent"
COL_PERSON = "Person i ledande ställning"
COL_ROLE = "Befattning"
COL_RELATED = "Närstående"
COL_NATURE = "Karaktär"
COL_INSTRUMENT_TYPE = "Instrumenttyp"
COL_ISIN = "ISIN"
COL_TRADE_DATE = "Transaktionsdatum"
COL_VOLUME = "Volym"
COL_PRICE = "Pris"
COL_CURRENCY = "Valuta"
COL_SHARE_PROGRAMME = "Är kopplad till aktieprogram"
COL_STATUS = "Status"

# Field values in FI's export (Swedish source text, with the English export's words too):
# an acquisition, a share, "yes", and the current (not revised or cancelled) version.
PURCHASE_NATURES = {"förvärv", "acquisition"}
SHARE_TYPES = {"aktie", "share"}
YES_VALUES = {"ja", "yes"}
CURRENT_STATUSES = {"aktuell", "current", ""}

# Words that differ between Yahoo's and FI's spelling of the same company:
# legal forms and share-class markers, dropped before names are compared.
_LEGAL_WORDS = {
    "ab", "publ", "asa", "oyj", "abp", "as", "a/s", "plc", "ltd", "limited", "inc",
    "corp", "corporation", "sa", "nv", "se", "ser", "class",
}


def issuer_key(name: str | None) -> str | None:
    """A company name reduced for matching: "AB Volvo (publ)" and "AB VOLVO" both give "volvo"."""
    if not name:
        return None
    text = re.sub(r"\bser\.?\s*[a-d]\b|\bclass\s+[a-d]\b", " ", name.casefold())
    words = [w for w in re.split(r"[^\w/]+", text) if w and w not in _LEGAL_WORDS]
    return " ".join(words) or None


# FI's role titles (Swedish source text) in English, most telling first: someone
# listed as both board member and CFO is shown as CFO. An unknown title is shown
# as FI wrote it.
ROLE_NAMES = (
    ("vice verkställande", "Deputy CEO"),
    ("vice vd", "Deputy CEO"),
    ("verkställande direktör", "CEO"),
    ("vd", "CEO"),
    ("ekonomichef", "CFO"),
    ("finanschef", "CFO"),
    ("finansdirektör", "CFO"),
    ("styrelseordförande", "Chair"),
    ("ordförande", "Chair"),
    ("annan ledande", "Senior executive"),
    ("styrelseledamot", "Board member"),
    ("styrelsesuppleant", "Deputy board member"),
    ("arbetstagarrepresentant", "Employee representative"),
    ("annan medlem", "Senior executive"),
    ("annan befattning", "Other insider"),
)


def english_role(role: str | None) -> str:
    """"Verkställande direktör (VD)" -> "CEO"; unknown titles unchanged."""
    if not role:
        return ""
    lowered = role.casefold()
    for words, english in ROLE_NAMES:
        if re.search(rf"(?<!\w){re.escape(words)}(?!\w)", lowered):
            return english
    return role


def _number(text) -> float | None:
    """A number in Swedish format: "1 234,50" (spaces may be non-breaking)."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    cleaned = re.sub(r"[\s  ]", "", str(text)).replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _get(url: str, params: dict[str, str] | None = None, quiet: bool = False) -> bytes | None:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.read()
    except Exception as exc:  # network errors, HTTP errors, timeouts
        (log.info if quiet else log.warning)("Finansinspektionen request failed (%s): %r", url.split("?")[0], exc)
        return None


def person_key(name: str) -> str:
    """First and last name only: FI lists the same person as "Adam Lundin" and "Adam Ian Lundin"."""
    words = name.casefold().split()
    return " ".join(words if len(words) < 3 else (words[0], words[-1]))


# --- Insider purchases -------------------------------------------------------


@dataclass(frozen=True)
class Purchase:
    """One insider purchase of shares, as FI published it."""

    issuer: str
    person: str
    role: str
    published: str  # ISO date
    trade_date: str  # ISO date
    shares: float
    price: float | None
    currency: str | None
    related: bool = False  # bought by a relative or company of the insider, not the insider
    isin: str | None = None
    source_id: str | None = None  # the announcement it was read from, outside Sweden

    @property
    def value(self) -> float | None:
        return self.shares * self.price if self.price is not None else None

    @property
    def key(self) -> str:
        """The same purchase gives the same key on every run."""
        return "|".join((issuer_key(self.issuer) or self.issuer, person_key(self.person), self.trade_date))


def decode_export(data: bytes) -> str:
    """FI's CSV export is UTF-16 with a byte-order mark; fall back to UTF-8."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    if len(data) > 1 and b"\x00" in data[:200]:
        return data.decode("utf-16-le")
    return data.decode("utf-8-sig", errors="replace")


def parse_insider_export(text: str) -> list[dict[str, str]]:
    """The export's rows as dicts keyed by column name (semicolon-separated).

    FI writes some values with no-break spaces, which match no keyword and
    can't wrap on a narrow screen, so all whitespace becomes plain spaces.
    """
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    rows = []
    for row in reader:
        rows.append({" ".join(key.split()): " ".join((value or "").split()) for key, value in row.items() if key})
    return rows


def purchase_from_row(row: dict[str, str]) -> Purchase | None:
    """A ``Purchase`` for a current, discretionary purchase of shares; None for anything else.

    Left out: sales and other transaction types, options and other
    instruments, trades linked to a share programme (not the insider's own
    choice), shares received at no price, and revised or cancelled reports.
    """
    if row.get(COL_NATURE, "").casefold() not in PURCHASE_NATURES:
        return None
    if row.get(COL_INSTRUMENT_TYPE, "").casefold() not in SHARE_TYPES:
        return None
    if row.get(COL_SHARE_PROGRAMME, "").casefold() in YES_VALUES:
        return None
    if row.get(COL_STATUS, "").casefold() not in CURRENT_STATUSES:
        return None
    shares = _number(row.get(COL_VOLUME))
    issuer = row.get(COL_ISSUER, "")
    published = row.get(COL_PUBLISHED, "")[:10]
    price = _number(row.get(COL_PRICE))
    if not shares or shares <= 0 or not issuer or not published or (price is not None and price <= 0):
        return None
    return Purchase(
        issuer=issuer,
        person=row.get(COL_PERSON, "") or "Unnamed insider",
        role=english_role(row.get(COL_ROLE, "")),
        published=published,
        trade_date=row.get(COL_TRADE_DATE, "")[:10] or published,
        shares=shares,
        price=price,
        currency=row.get(COL_CURRENCY) or None,
        related=row.get(COL_RELATED, "").casefold() in YES_VALUES,
        isin=row.get(COL_ISIN) or None,
    )


def drop_joint_purchases(purchases: list[Purchase]) -> list[Purchase]:
    """Without purchases that three or more insiders made on the same day at the same price.

    That is a share programme, an allotment in a listing or share issue, or
    one deal split between them: arranged for the group, so it says nothing
    about what each of them thinks. Companies often leave FI's programme
    column empty. Must run on single fills, before ``merge_same_day``
    averages their prices.
    """
    def deal(p: Purchase) -> tuple:
        return (issuer_key(p.issuer), p.trade_date, p.price, p.currency)

    buyers: dict[tuple, set[str]] = {}
    for p in purchases:
        if p.price is not None:
            buyers.setdefault(deal(p), set()).add(person_key(p.person))
    return [p for p in purchases if len(buyers.get(deal(p), ())) < JOINT_MIN_PEOPLE]


def merge_same_day(purchases: list[Purchase]) -> list[Purchase]:
    """One purchase per insider, company and trade day, in the order given.

    FI lists each fill of an order on its own row, so one purchase can fill a
    page. Shares are summed and the price is the average paid.
    """
    groups: dict[tuple, list[Purchase]] = {}
    for p in purchases:
        groups.setdefault((p.key, p.currency), []).append(p)
    merged = []
    for rows in groups.values():
        first = rows[0]
        shares = sum(p.shares for p in rows)
        values = [p.value for p in rows if p.value is not None]
        merged.append(
            replace(
                first,
                shares=shares,
                price=sum(values) / shares if len(values) == len(rows) else None,
                published=max(p.published for p in rows),
                related=all(p.related for p in rows),
            )
        )
    return merged


def _fetch_insider_rows(start: date, end: date) -> list[dict[str, str]] | None:
    query = {
        "SearchFunctionType": "Insyn",
        "Publiceringsdatum.From": start.isoformat(),
        "Publiceringsdatum.To": end.isoformat(),
        "button": "export",
    }
    # The register now and then times out and answers the next request.
    answers = (_get(INSIDER_EXPORT_URL, query) for _ in range(INSIDER_ATTEMPTS))
    data = next((answer for answer in answers if answer is not None), None)
    if data is None:
        return None
    try:
        return parse_insider_export(decode_export(data))
    except (UnicodeDecodeError, csv.Error) as exc:
        log.warning("could not read FI's insider export: %r", exc)
        return None


def _insider_rows(start: date, end: date) -> list[dict[str, str]] | None:
    """The register's rows from ``start`` to ``end``, one day at a time if FI's row cap cut the answer short."""
    rows = _fetch_insider_rows(start, end)
    if rows is None or len(rows) < INSIDER_EXPORT_CAP:
        return rows
    if start == end:
        log.warning("FI's insider export for %s hit its row cap; some trades are missing", start)
        return rows
    rows = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if day.weekday() >= 5:  # FI publishes on weekdays
            continue
        day_rows = _insider_rows(day, day)
        if day_rows is None:
            return None
        rows.extend(day_rows)
    return rows


def fetch_insider_purchases(today: date, days: int = INSIDER_WINDOW_DAYS) -> list[Purchase] | None:
    """Every insider purchase of shares FI published in the last ``days`` days, newest first; None on failure.

    Fetched in parts, since FI cuts longer answers short. A failed part fails
    the whole, so that missing trades never look like no trades.
    """
    first = today - timedelta(days=days - 1)
    starts = [first + timedelta(days=offset) for offset in range(0, days, INSIDER_CHUNK_DAYS)]
    with ThreadPoolExecutor(INSIDER_WORKERS) as pool:
        parts = list(pool.map(
            lambda start: _insider_rows(start, min(start + timedelta(days=INSIDER_CHUNK_DAYS - 1), today)), starts
        ))
    purchases = []
    for rows in parts:
        if rows is None:
            return None
        purchases.extend(purchase for purchase in map(purchase_from_row, rows) if purchase is not None)
    purchases.sort(key=lambda p: (p.published, p.trade_date), reverse=True)
    return merge_same_day(drop_joint_purchases(purchases))


@dataclass(frozen=True)
class InsiderSummary:
    purchases: list[Purchase]  # newest first
    people: int  # different insiders who bought in the window

    @property
    def cluster(self) -> bool:
        return self.people >= CLUSTER_MIN_PEOPLE


def summarize_purchases(purchases: list[Purchase], company_name: str | None) -> InsiderSummary | None:
    """The company's purchases from the window, or None when there were none."""
    key = issuer_key(company_name)
    if key is None:
        return None
    return summary_of([p for p in purchases if issuer_key(p.issuer) == key])


def summary_of(own: list[Purchase]) -> InsiderSummary | None:
    """One company's purchases summed up; None when there are none."""
    return InsiderSummary(purchases=own, people=len({person_key(p.person) for p in own})) if own else None


# --- Short interest ----------------------------------------------------------

_ODS_NS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
}
# Repeated empty cells and rows pad ODS sheets to their full size; cap them.
_MAX_REPEAT = 50


def read_ods_rows(data: bytes) -> list[list[str]]:
    """The first sheet of an OpenDocument spreadsheet as rows of text, empty rows dropped.

    Numeric cells give their exact value (``office:value``), not the
    displayed, rounded text. No dependency beyond the standard library.
    """
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml")
    root = ElementTree.fromstring(content)
    table = root.find(".//table:table", _ODS_NS)
    if table is None:
        return []
    cell_tags = {f"{{{_ODS_NS['table']}}}table-cell", f"{{{_ODS_NS['table']}}}covered-table-cell"}
    repeat_attr = f"{{{_ODS_NS['table']}}}number-columns-repeated"
    value_attr = f"{{{_ODS_NS['office']}}}value"
    date_attr = f"{{{_ODS_NS['office']}}}date-value"
    type_attr = f"{{{_ODS_NS['office']}}}value-type"
    rows = []
    for row in table.iter(f"{{{_ODS_NS['table']}}}table-row"):
        cells: list[str] = []
        for cell in row:
            if cell.tag not in cell_tags:
                continue
            value = cell.get(value_attr) or cell.get(date_attr)
            if value is not None and cell.get(type_attr) == "percentage":
                value = repr(float(value) * 100)  # stored as a fraction; the file's columns say "%"
            if value is None:
                value = "\n".join("".join(p.itertext()) for p in cell.findall("text:p", _ODS_NS))
            repeat = min(int(cell.get(repeat_attr, "1")), _MAX_REPEAT)
            cells.extend([value.strip()] * repeat)
        while cells and not cells[-1]:
            cells.pop()
        if cells:
            rows.append(cells)
    return rows


_XLSX_NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _column_index(reference: str) -> int:
    """"C7" -> 2 (zero-based column of a cell reference)."""
    letters = re.match(r"[A-Z]+", reference.upper())
    index = 0
    for letter in letters.group(0) if letters else "A":
        index = index * 26 + ord(letter) - ord("A") + 1
    return index - 1


def read_xlsx_rows(data: bytes) -> list[list[str]]:
    """The first sheet of an Excel (.xlsx) workbook as rows of text, empty rows dropped."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            strings = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in item.iter(f"{{{_XLSX_NS['main']}}}t"))
                      for item in strings.findall("main:si", _XLSX_NS)]
        sheets = sorted(n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        if not sheets:
            return []
        first = min(sheets, key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[1]).group(0)))
        sheet = ElementTree.fromstring(archive.read(first))
    rows = []
    for row in sheet.iter(f"{{{_XLSX_NS['main']}}}row"):
        cells: dict[int, str] = {}
        for position, cell in enumerate(row.findall("main:c", _XLSX_NS)):
            kind = cell.get("t")
            if kind == "inlineStr":
                value = "".join(t.text or "" for t in cell.iter(f"{{{_XLSX_NS['main']}}}t"))
            else:
                v = cell.find("main:v", _XLSX_NS)
                value = v.text if v is not None and v.text is not None else ""
                if kind == "s" and value.isdigit() and int(value) < len(shared):
                    value = shared[int(value)]
            column = _column_index(cell.get("r")) if cell.get("r") else position
            cells[column] = value.strip()
        if any(cells.values()):
            width = max(cells) + 1
            line = [cells.get(i, "") for i in range(width)]
            while line and not line[-1]:
                line.pop()
            rows.append(line)
    return rows


def read_spreadsheet_rows(data: bytes) -> list[list[str]]:
    """Rows of an OpenDocument (.ods) or Excel (.xlsx) file: FI has published both."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
    if "content.xml" in names:
        return read_ods_rows(data)
    if "xl/workbook.xml" in names:
        return read_xlsx_rows(data)
    raise ValueError("neither an OpenDocument nor an Excel file")


def _iso_date(text: str | None) -> str | None:
    """An ISO date from "2026-12-03", "2026-12-03 00:00:00" or an Excel day number."""
    if not text:
        return None
    if re.fullmatch(r"\d{5}(\.0+)?", text):  # Excel stores dates as days since 1899-12-30
        return (date(1899, 12, 30) + timedelta(days=int(float(text)))).isoformat()
    return text[:10]


@dataclass(frozen=True)
class ShortPosition:
    issuer: str
    percent: float  # fraction of the share capital: 0.0123 = 1.23%
    as_of: str | None  # date of the latest reported position, ISO


def parse_short_aggregate(rows: list[list[str]]) -> dict[str, ShortPosition]:
    """FI's aggregate file, keyed by ``issuer_key``.

    The file starts with a few title rows; the header is the first row with
    an "LEI" column. Columns are found by their header words, so a reordered
    file still reads.
    """
    for index, header in enumerate(rows):  # noqa: B007 (index is used after the loop)
        lowered = [cell.casefold() for cell in header]
        if any("lei" in cell for cell in lowered):
            break
    else:
        return {}
    lei_col = next(i for i, cell in enumerate(lowered) if "lei" in cell)
    # Swedish header words (source text): "procent"/"%" for the share, "datum" for the date.
    pct_col = next((i for i, cell in enumerate(lowered) if "%" in cell or "procent" in cell or "percent" in cell), None)
    date_col = next((i for i, cell in enumerate(lowered) if "datum" in cell or "date" in cell), None)
    name_col = next((i for i in range(len(lowered)) if i not in (lei_col, pct_col, date_col)), None)
    if pct_col is None or name_col is None:
        return {}

    positions = {}
    for row in rows[index + 1:]:
        if len(row) <= max(pct_col, name_col):
            continue
        key = issuer_key(row[name_col])
        percent = _number(row[pct_col])
        if key is None or percent is None:
            continue
        as_of = _iso_date(row[date_col]) if date_col is not None and len(row) > date_col else None
        positions[key] = ShortPosition(issuer=row[name_col], percent=percent / 100, as_of=as_of)
    return positions


# A quoted URL or path that names the aggregate file ("Aggregat", "aggregerade",
# "aggregate"): FI's Swedish and English wording.
_AGGREGATE_LINK = re.compile(r"""["']([^"'<>\s]*aggreg[^"'<>\s]*)["']""", re.IGNORECASE)


def aggregate_links(page_html: str, page_url: str) -> list[str]:
    """Links on a register page that look like the aggregate file's download, absolute, in page order."""
    links = []
    for match in _AGGREGATE_LINK.finditer(page_html):
        link = urllib.parse.urljoin(page_url, unescape(match.group(1)))
        is_page = link.rstrip("/").lower().endswith((".pdf", ".css", ".js", ".png", ".svg"))
        if link.startswith("http") and not is_page and link not in links:
            links.append(link)
    return links


def short_aggregate_candidates() -> list[str]:
    """Addresses to try for the aggregate file: links found on FI's pages first, then the known ones."""
    found: list[str] = []
    for page in SHORT_REGISTER_PAGES:
        data = _get(page, quiet=True)
        if data is None:
            continue
        for link in aggregate_links(data.decode("utf-8", errors="replace"), page):
            if link not in found:
                found.append(link)
    return found + [url for url in SHORT_AGGREGATE_URLS if url not in found]


class _TableParser(HTMLParser):
    """Rows of every HTML table on a page, as cell text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def html_table_rows(page_html: str) -> list[list[str]]:
    parser = _TableParser()
    parser.feed(page_html)
    parser.close()
    return parser.rows


# Fewer issuers than this in the page's table suggests it is paged or cut,
# which would make stocks look like they dropped below 0.1%.
MIN_SHORT_ISSUERS = 50


def fetch_short_positions_from_page() -> dict[str, ShortPosition] | None:
    """The per-issuer totals from the table on FI's register page; None if it can't be read.

    The page lists every issuer with its LEI, the date of the latest
    position and "Summa blankning %": the same data as the aggregate file,
    without a download whose address keeps moving.
    """
    for page in SHORT_REGISTER_PAGES:
        data = _get(page, quiet=True)
        if data is None:
            continue
        positions = parse_short_aggregate(html_table_rows(data.decode("utf-8", errors="replace")))
        if len(positions) >= MIN_SHORT_ISSUERS:
            return positions
        if positions:
            log.warning("FI's short register page listed only %d issuers; not used", len(positions))
    return None


def _is_spreadsheet(data: bytes) -> bool:
    return data[:2] == b"PK"  # .ods and .xlsx are zip files; an HTML page is not


def fetch_short_positions() -> dict[str, ShortPosition] | None:
    """Total short interest per issuer (0.1% or more); None when FI can't be reached or read.

    Read from the table on FI's register page; the aggregate file is the
    fallback.
    """
    try:
        positions = fetch_short_positions_from_page()
    except Exception as exc:  # an unexpected page layout must not stop the file fallback
        log.info("could not read FI's short register page: %r", exc)
        positions = None
    if positions:
        return positions
    data = None
    for url in short_aggregate_candidates():
        answer = _get(url, quiet=True)
        if answer is not None and _is_spreadsheet(answer):
            data = answer
            break
    if data is None:
        log.warning("FI's short positions file could not be downloaded")
        return None
    try:
        positions = parse_short_aggregate(read_spreadsheet_rows(data))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, ValueError) as exc:
        log.warning("could not read FI's short positions file: %r", exc)
        return None
    if not positions:
        log.warning("FI's short positions file had no rows that could be read")
        return None
    return positions


# What each watchlist stock's short interest was on earlier runs, so the next
# report can give the weekly change. Kept next to the seen-news memory:
#   {"version": 1, "tickers": {"SWEC-B.ST": {"2026-12-06": 0.0123, "2026-11-29": null}}}
# null means "below 0.1%" (not in FI's file that day).
SHORT_STATE_VERSION = 1
SHORT_STATE_NAME = "short_interest.json"
SHORT_KEEP_DAYS = 60
# A value at least this old counts as "last week's".
WEEK_MIN_DAYS = 6


def short_state_path() -> Path:
    return seen_news_path().parent / SHORT_STATE_NAME


@dataclass
class ShortHistory:
    tickers: dict[str, dict[str, float | None]] = field(default_factory=dict)

    def week_ago(self, ticker: str, today: date) -> tuple[str, float | None] | None:
        """The newest value recorded at least ``WEEK_MIN_DAYS`` days ago, as (date, value)."""
        cutoff = (today - timedelta(days=WEEK_MIN_DAYS)).isoformat()
        earlier = [(day, value) for day, value in self.tickers.get(ticker.upper(), {}).items() if day <= cutoff]
        return max(earlier) if earlier else None

    def record(self, ticker: str, today: date, value: float | None) -> None:
        self.tickers.setdefault(ticker.upper(), {})[today.isoformat()] = value

    def prune(self, today: date, keep_days: int = SHORT_KEEP_DAYS) -> None:
        cutoff = (today - timedelta(days=keep_days)).isoformat()
        for ticker in list(self.tickers):
            kept = {day: value for day, value in self.tickers[ticker].items() if day >= cutoff}
            if kept:
                self.tickers[ticker] = kept
            else:
                del self.tickers[ticker]


def load_short_history(path: Path | None = None) -> ShortHistory:
    """Read the state; a missing or damaged file starts empty (no weekly change yet)."""
    path = short_state_path() if path is None else Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ShortHistory()
    tickers = data.get("tickers") if isinstance(data, dict) else None
    if data.get("version") != SHORT_STATE_VERSION or not isinstance(tickers, dict):
        return ShortHistory()
    clean = {}
    for ticker, values in tickers.items():
        if isinstance(values, dict):
            clean[str(ticker).upper()] = {
                str(day): (None if value is None else _number(value)) for day, value in values.items()
            }
    return ShortHistory(tickers=clean)


def save_short_history(history: ShortHistory, path: Path | None = None) -> Path:
    """Write the state atomically."""
    path = short_state_path() if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"version": SHORT_STATE_VERSION, "tickers": history.tickers}, indent=1, sort_keys=True) + "\n"
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    return path


@dataclass(frozen=True)
class ShortSummary:
    percent: float | None  # None: below 0.1% now
    as_of: str | None
    previous: float | None  # last week's value; None: below 0.1% or unknown
    previous_day: str | None  # when last week's value was recorded; None: no earlier run

    @property
    def change(self) -> float | None:
        if self.previous_day is None:
            return None
        return (self.percent or 0.0) - (self.previous or 0.0)


@dataclass
class Registers:
    """Both registers for one run, shared by the stock threads."""

    today: date
    purchases: list[Purchase] | None = None  # None: the insider register failed
    shorts: dict[str, ShortPosition] | None = None  # None: the short register failed
    history: ShortHistory = field(default_factory=ShortHistory)
    abroad: NordicInsiders | None = None  # Norway, Denmark and Finland, asked when a stock needs them
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def insiders(self, company_name: str | None, ticker: str = "") -> InsiderSummary | None:
        """The company's insider purchases, from the source that covers the ticker's exchange."""
        if self.abroad is not None and self.abroad.covers(ticker):
            return summary_of(self.abroad.purchases(ticker, [company_name]) or [])
        if self.purchases is None:
            return None
        return summarize_purchases(self.purchases, company_name)

    def short_interest(self, ticker: str, company_name: str | None) -> ShortSummary | None:
        """This week's short interest and last week's; None when there is nothing to show.

        Records today's value for the next run. A stock that was never in
        FI's file shows nothing, since it can't be told apart from a name
        that didn't match.
        """
        key = issuer_key(company_name)
        if self.shorts is None or key is None:
            return None
        position = self.shorts.get(key)
        percent = position.percent if position else None
        with self._lock:
            earlier = self.history.week_ago(ticker, self.today)
            self.history.record(ticker, self.today, percent)
        previous_day, previous = earlier if earlier else (None, None)
        if percent is None and previous is None:
            return None
        return ShortSummary(
            percent=percent,
            as_of=position.as_of if position else None,
            previous=previous,
            previous_day=previous_day,
        )


def load_registers(today: date) -> Registers:
    """Fetch both registers and the short-interest history. Never raises."""
    registers = Registers(today=today, history=load_short_history())
    try:
        registers.purchases = fetch_insider_purchases(today)
    except Exception as exc:
        log.warning("FI insider register failed: %r", exc)
    try:
        registers.shorts = fetch_short_positions()
    except Exception as exc:
        log.warning("FI short register failed: %r", exc)
    return registers


def save_registers_state(registers: Registers) -> None:
    """Store this run's short interest for next week's change; never loses the report."""
    if registers.shorts is None:
        return
    try:
        registers.history.prune(registers.today)
        save_short_history(registers.history)
    except OSError as exc:
        log.warning("could not save the short-interest state: %s", exc)
