"""Reads the EU's form for managers' transactions out of a PDF.

Most Danish companies attach the form to an announcement that says nothing
itself. Every company makes its own PDF of the same table, so this goes by
where on the page each piece of text stands: an answer belongs to the last
field name above it, either in a column to the right of the names or, in the
Danish authority's own version, right below them. Some companies type into
the form's fields instead; those texts are read from the fields.

``read_forms`` gives the trades as written, one per "Nature of the
transaction"; ``insider_notices.purchases_from_forms`` decides which of them
are purchases. A trade gets its shares and price only when the prices and
volumes agree with the form's own totals.

Nothing here raises: a PDF without a form that can be read, such as a scanned
page, gives an empty list.
"""
from __future__ import annotations

import io
import logging
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from itertools import pairwise, product

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTChar, LTTextLine
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pdfminer.pdftypes import resolve1
from pdfminer.utils import decode_text

from weekly_close.insider_notices import CURRENCY, NUMBER, FormTrade, iso_day, number, whole

log = logging.getLogger(__name__)
logging.getLogger("pdfminer").setLevel(logging.ERROR)  # it warns about colors and fonts that don't matter here

MAX_PAGES = 40

# What the field names in the form begin with, in English and Danish (source text). Long names are
# broken over lines, so their first words are enough. An empty kind is a field whose answer is not used.
_FIELDS = tuple((re.compile(rf"(?:[-–—•]\s*)?(?:{words})\s*:?", re.IGNORECASE), kind) for words, kind in (
    (r"details of the (?:reporting )?person.*|(?:nærmere )?oplysninger om personen.*", "person"),
    (r"details of the issuer.*|(?:nærmere )?oplysninger om udstederen.*", "issuer"),
    (r"details of the transactions?\b.*|(?:nærmere )?oplysninger om transaktionen.*", ""),
    (r"reason for (?:the )?notification|årsag til indberetningen", ""),
    (r"(?:full )?name|navn", "name"),
    (r"position ?/ ?(?:status|title)|position|stilling ?/ ?(?:titel|status)|stilling", "position"),
    (r"initial(?: noti\S*)?(?: ?/ ?(?:amend\S*)?)?|første indberetning(?: ?/ ?(?:æn\S*)?)?", ""),
    (r"lei(?:[ -]?(?:code|kode))?", ""),
    (r"description of the\b.*|beskrivelse af det\b.*", "instrument"),
    (r"identification code|identifikationskode", ""),
    (r"nature of(?: the)?(?: transactions?)?|name of transaction|transaktionens(?: art)?", "nature"),
    (r"price(?:\(s\)|s)?(?: and(?: volume.*)?)?|pris(?:\(er\)|er)?(?: og(?: mængde.*)?)?", "prices"),
    (r"volume(?:\(s\)|s)?|mængde(?:\(r\)|r)?", "volumes"),
    (r"aggregated(?: information.*)?|aggregerede(?: oplysninger.*)?|aggregated volume|aggregeret mængde", "total"),
    (r"date of(?: the)?(?: transactions?)?|dato for(?: transaktionen)?", "date"),
    (r"place of(?: the)?(?: transactions?)?|sted for(?: transaktionen)?", ""),
))
_NUMBERING = re.compile(r"^(?:\d{1,2}\.?|[a-f][.)])\s+")
_DANISH = re.compile(r"transaktionens|dato for|mængde", re.IGNORECASE)
_PRICE_HEADING = re.compile(r"(?:unit )?(?:price|pris)(?:\(s\)|\(er\)|s|er)?(?: (?:in|i) \w+)?\s*:?", re.IGNORECASE)
_VOLUME_HEADING = re.compile(r"(?:volume|mængde)(?:\(s\)|\(r\)|s|r)?\s*:?", re.IGNORECASE)
_TOTAL_HEADING = re.compile(r"(?:total|samlet|aggregated|aggregeret)\b[^\d]*", re.IGNORECASE)
_RANGE = re.compile(r"\b(?:min|max|lowest|highest|laveste|højeste)", re.IGNORECASE)
_AMOUNT = re.compile(rf"(?<![\w.,])(?:{NUMBER})(?![\w,]|\.\d)(?!\s*%)")
_MONEY = re.compile(rf"(?<!\w)(?:{CURRENCY})(?!\w)", re.IGNORECASE)
_AT_PRICE = re.compile(rf"(?P<count>{NUMBER}) (?:stk\.?|shares|aktier) (?:til kurs|à|at)[^\d]{{0,15}}(?P<price>{NUMBER})", re.IGNORECASE)  # "73 stk. til kurs 6.860"
_GAP = re.compile(r"\s{2,}")
WIDE_GAP = 1.5  # between two cells of a table, in heights of the text
FOOTER_GAP = 2.5  # between a table and what follows it at the end of a page
NEAR = 0.02  # how far the prices times the volumes may be from the form's total


@dataclass(frozen=True)
class Piece:
    """Text standing together on one line of a page; ``top`` grows downwards."""

    text: str
    left: float
    top: float
    height: float

    @property
    def middle(self) -> float:
        return self.top + self.height / 2


@dataclass
class Page:
    width: float
    pieces: list[Piece]


@dataclass
class Field:
    """A field name on the page and the pieces of its answer, in reading order."""

    kind: str
    label: Piece
    answer: list[Piece] = field(default_factory=list)

    def rows(self) -> list[list[Piece]]:
        rows: list[list[Piece]] = []
        for piece in sorted(self.answer, key=lambda piece: piece.middle):
            if rows and abs(rows[-1][0].middle - piece.middle) < piece.height / 2:
                rows[-1].append(piece)
            else:
                rows.append([piece])
        return [sorted(row, key=lambda piece: piece.left) for row in rows]

    @property
    def text(self) -> str:
        return " ".join(piece.text for row in self.rows() for piece in row)


def _kind(text: str) -> str | None:
    """Which field a text is the name of, "" for one not used; None for any other text."""
    text = _NUMBERING.sub("", text.strip())
    return next((kind for words, kind in _FIELDS if words.fullmatch(text)), None)


# --- The page -----------------------------------------------------------------


def _pieces(item, height: float) -> Iterator[Piece]:
    """The lines of text in a page's layout; a field name and its answer on one line are taken apart."""
    if not isinstance(item, LTTextLine):
        for part in item if hasattr(item, "__iter__") else ():
            yield from _pieces(part, height)
        return
    glyphs = [(char, part.x0 if isinstance(part, LTChar) else None) for part in item for char in part.get_text()]
    text = "".join(char for char, _ in glyphs)
    cuts = [0]
    for gap in _GAP.finditer(text.rstrip()):
        if gap.start() and _kind(text[:gap.start()]) is not None:
            cuts = [0, gap.end()]
    placed = [(index, part.x0, part.x1) for index, part in enumerate(item) if isinstance(part, LTChar) and part.get_text().strip()]
    for (_, _, end), (index, start, _) in pairwise(placed):
        if start - end > WIDE_GAP * item.height and len(glyphs) == len(item):
            cuts.append(index)  # another cell of the table
    cuts = sorted(set(cuts))
    for start, end in zip(cuts, [*cuts[1:], len(text)], strict=True):
        words = " ".join(text[start:end].split())
        left = next((left for char, left in glyphs[start:end] if left is not None and not char.isspace()), item.x0)
        if words:
            yield Piece(words, left, height - item.y1, item.height)


def _typed(page, height: float) -> Iterator[Piece]:
    """What was typed into the form's own fields."""
    for reference in resolve1(page.annots) or []:
        note = resolve1(reference)
        if not isinstance(note, dict) or "Rect" not in note:
            continue
        value = resolve1(note.get("V") or (resolve1(note.get("Parent")) or {}).get("V"))
        if not isinstance(value, bytes):
            continue
        left, low, _, high = (float(resolve1(x)) for x in resolve1(note["Rect"]))
        lines = [" ".join(line.split()) for line in re.split(r"[\r\n]+", decode_text(value))]
        lines = [line for line in lines if line]
        step = (high - low) / max(len(lines), 1)
        for index, line in enumerate(lines):
            yield Piece(line, left, height - high + index * step, step)


def _pages(data: bytes) -> list[Page]:
    resources = PDFResourceManager()
    device = PDFPageAggregator(resources, laparams=LAParams())
    interpreter = PDFPageInterpreter(resources, device)
    pages = []
    for page in PDFPage.get_pages(io.BytesIO(data), maxpages=MAX_PAGES):
        interpreter.process_page(page)
        layout = device.get_result()
        pages.append(Page(layout.width, [*_pieces(layout, layout.height), *_typed(page, layout.height)]))
    return pages


def _fields(page: Page) -> list[Field]:
    """The page's fields from top to bottom, each with its answer."""
    named = [Field(kind, piece) for piece in page.pieces if (kind := _kind(piece.text)) is not None]
    beside = []
    for one in named:
        level = [p.left for p in page.pieces if _kind(p.text) is None and p.left > one.label.left + 40
                 and abs(p.middle - one.label.middle) < p.height]
        if one.kind in ("name", "position", "nature", "date") and level:
            beside.append(min(level))
    column = sorted(beside)[len(beside) // 2] - 15 if beside else None
    # "Price(s)" and "Volume(s)" also stand over the answers, and "volume(s)" is the second line of a name:
    # they are fields of their own only in the version with the answers below the names.
    fields = sorted(
        (one for one in named if column is None or (one.label.left < column and one.kind != "volumes")),
        key=lambda one: (round(one.label.top), one.label.left),
    )
    labels = {id(one.label) for one in fields}
    for piece in page.pieces:
        if id(piece) in labels or (column is not None and piece.left < column):
            continue
        above = [
            one for one in fields
            if one.label.top <= piece.middle and (column is not None or (one.label.left < page.width / 2) == (piece.left < page.width / 2))
        ]
        if not above:
            continue
        heading = any(words.fullmatch(piece.text) for words in (_PRICE_HEADING, _VOLUME_HEADING))
        if heading and above[-1].kind == "nature":  # the table starts a little above its name
            above = [one for one in fields if one.kind == "prices" and one.label.top > above[-1].label.top] or above
            above = above[:1]
        above[-1].answer.append(piece)
    if fields:
        _drop_footer(fields[-1])
    return fields


def _drop_footer(last: Field) -> None:
    rows = last.rows()
    for before, after in pairwise(rows):
        if after[0].top - before[0].top > (FOOTER_GAP + 1) * before[0].height:
            last.answer = [piece for row in rows[:rows.index(after)] for piece in row]
            return


# --- Prices and volumes ---------------------------------------------------------


def _numbers(pieces: Iterable[Piece]) -> list[str]:
    return [match[0] for piece in pieces for match in _AMOUNT.finditer(piece.text)]


def _values(text: str) -> list[float]:
    """A price or total can be meant in two ways: "1.234" is 1234 to a Dane and 1.234 to others."""
    return list(dict.fromkeys(value for comma in (False, True) if (value := number(text, comma)) is not None))


def _near(one: float, other: float, within: float = NEAR) -> bool:
    return abs(one - other) <= within * abs(other)


def _table(prices: Field | None, volumes: Field | None) -> tuple[list[str], list[str]]:
    """The numbers in the price column and in the volume column."""
    if prices is None:
        return [], []
    if volumes is not None:
        return _numbers(prices.answer), _numbers(volumes.answer)
    found: tuple[list[str], list[str]] = ([], [])
    headings: list[tuple[float, int]] = []
    for row in prices.rows():
        kinds = [
            (piece.left, column) for piece in row
            for column, words in enumerate((_PRICE_HEADING, _VOLUME_HEADING, _TOTAL_HEADING)) if words.fullmatch(piece.text)
        ]
        if kinds and not any(_numbers([piece]) for piece in row):
            headings = headings if len(kinds) < len(headings) else kinds
            continue
        if any(_RANGE.search(piece.text) or _TOTAL_HEADING.match(piece.text) for piece in row):
            continue
        for piece in row:
            if not (inside := _numbers([piece])):
                continue
            if len(headings) > 1:
                column = min(headings, key=lambda heading: abs(heading[0] - piece.left))[1]
                if column < 2:
                    found[column].append(inside[0])
            elif match := _AT_PRICE.search(piece.text):
                found[0].append(match["price"])
                found[1].append(match["count"])
            elif len(inside) == 1:
                found[0 if _MONEY.search(piece.text) or _PRICE_HEADING.match(piece.text) else 1].append(inside[0])
    return found


def _lot(prices: Field | None, volumes: Field | None, total: Field | None, danish: bool) -> tuple[float, float] | None:
    """Shares and price per share; None when the form contradicts itself or leaves one of them out."""
    each, counts = _table(prices, volumes)
    # Some write the total under the prices.
    under = [piece for piece in prices.answer if _TOTAL_HEADING.match(piece.text)] if prices else []
    stated = _numbers(total.answer if total else under)
    shares = [whole(text) or 0.0 for text in counts]
    amounts = [value for text in stated for value in _values(text)]
    if each and len(each) == len(shares) and all(shares):
        bought = sum(shares)
        for comma in (danish, not danish):
            values = [number(text, comma) or 0.0 for text in each]
            average = sum(value * count for value, count in zip(values, shares, strict=True)) / bought
            if not stated:
                return bought, average
            if bought not in [whole(text) for text in stated]:
                continue
            if len(stated) == 1 or any(_near(amount, average) or _near(amount, average * bought) for amount in amounts):
                return bought, average
            if any(_near(amount, sum(values)) for amount in amounts):  # the amounts paid, in the place of the prices
                return bought, sum(values) / bought
    # The total alone, when one of the prices or a price in the total itself bears it out.
    known = [value for text in each for value in _values(text)]
    known += [value / count for text, count in zip(each, shares, strict=False) for value in _values(text) if count]
    for first, second in product(stated, stated):
        count = whole(first)
        if first is second or not count or count < 2:
            continue
        for amount in _values(second):
            if any(price > 0 and price != amount and _near(amount / count, price, 0.1) for price in (*known, *amounts)):
                return count, amount / count
            if each and any(price == amount for price in known) and count in shares:
                return count, amount
    return None


# --- The form -------------------------------------------------------------------


def read_forms(data: bytes) -> list[FormTrade]:
    """The trades in a PDF's forms, as written; empty when there is no form that can be read."""
    try:
        pages = _pages(data)
    except Exception as exc:  # pdfminer raises many kinds on a file that is damaged or no PDF
        log.warning("could not read an insider form: %r", exc)
        return []
    danish = any(_DANISH.search(piece.text) for page in pages for piece in page.pieces)
    return list(_trades((one for page in pages for one in _fields(page)), danish))


def _stacked(rows: list[list[Piece]]) -> list[Piece]:
    """Rows from two fields, which can be on two pages, one below the other."""
    return [replace(piece, top=index * 2 * piece.height) for index, row in enumerate(rows) for piece in row]


def _trades(fields: Iterable[Field], danish: bool) -> Iterator[FormTrade]:
    person = position = instrument = ""
    about_issuer = False
    open_trade: dict[str, Field] = {}

    def finished() -> Iterator[FormTrade]:
        if "nature" not in open_trade and not (person and "prices" in open_trade):
            return
        lot = _lot(open_trade.get("prices"), open_trade.get("volumes"), open_trade.get("total"), danish)
        money = [match[0] for kind in ("prices", "total") if kind in open_trade for match in _MONEY.finditer(open_trade[kind].text)]
        yield FormTrade(
            person=person, position=position, instrument=instrument, nature=open_trade["nature"].text if "nature" in open_trade else "",
            shares=lot[0] if lot else None, price=lot[1] if lot else None, currency=money[0] if money else None,
            day=iso_day(open_trade["date"].text) if "date" in open_trade else None,
        )

    for one in fields:
        # Where the answers stand below the names, the instrument and the nature are side by side.
        beside = one.kind == "instrument" and open_trade.keys() == {"nature"}
        if one.kind in ("person", "instrument", "nature") and open_trade and not beside:
            yield from finished()
            open_trade = {}
        if one.kind == "person":
            person = position = instrument = ""
            about_issuer = False
        elif one.kind == "issuer":
            about_issuer = True
        elif one.kind == "name" and not about_issuer and one.answer:
            person = one.rows()[0][0].text
        elif one.kind == "position":
            position = one.text
        elif one.kind == "instrument":
            instrument = one.text
        elif one.kind == "nature":
            open_trade["nature"] = one
        elif one.kind in ("prices", "volumes", "total", "date"):
            # The total has a volume and a price of its own.
            kind = "total" if "total" in open_trade and one.kind != "date" else one.kind
            if kind in open_trade:
                rows = open_trade[kind].rows() + one.rows()
                open_trade[kind] = Field(kind, open_trade[kind].label, _stacked(rows))
            else:
                open_trade[kind] = one
    yield from finished()
