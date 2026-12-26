"""Reads insider purchases out of the notices companies publish in Norway, Denmark and Finland.

Sweden has a register with one row per trade (``fi_registers.py``). In the
other Nordic markets each trade is a company announcement: a sentence ("has
today bought 500 shares at a price of NOK 512.25 per share"), or the EU's
standard form written out as text. ``purchases_from_notice`` handles both and
gives the same ``Purchase`` as the Swedish register.

It prefers missing a purchase to making one up: a sentence needs a buyer, a
number of shares and a price, and anything that smells of options, share
programmes, share issues or lending is left out.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace

from weekly_close.fi_registers import Purchase, issuer_key

# Titles in English, Norwegian and Danish (source text), most telling first.
ROLES = (
    (r"deputy (?:ceo|chief executive)|viseadministrerende|vice ?administrerende", "Deputy CEO"),
    (r"\bcfo\b|chief financial|finansdirektør|finance director|økonomidirektør|økonomisjef|konserndirektør finans", "CFO"),
    (r"\bceo\b|chief executive|managing director|administrerende direktør|adm\.? ?dir|daglig leder|konsernsjef|konserndirektør og ceo", "CEO"),
    (r"(?:vice|deputy)[ -]?chair|nestleder|næstformand", "Vice chair"),
    (r"chair|styreleder|styrets leder|formand|bestyrelsesformand", "Chair"),
    (r"board|director\b|styremedlem|varamedlem|bestyrelse|deputy member", "Board member"),
    (r"\bc[a-z]o\b|evp|svp|vice president|executive|manager|management|head of|direktør|leder|chief", "Senior executive"),
)

NUMBER = r"\d{1,3}(?:[ .,’'\u00a0]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
CURRENCY = r"NOK|DKK|EUR|SEK|USD|CAD|GBP|kroner|kr\.?|€"
_CURRENCIES = {"kroner": None, "kr": None, "kr.": None, "€": "EUR"}
# English and Norwegian or Danish words (source text) that mean a trade is not the insider's own purchase in the market.
_NOT_A_CHOICE = re.compile(
    r"option|opsjon|\bRSU|restricted|award|grant|tildel|incentive|insentiv|program|\bplan\b|\blti\b|bonus|remuneration|"
    r"\bfees?\b|honorar|matching|employee|ansatte|warrant|tegningsrett|subscri|tegnet|tegning|rights issue|emisjon|"
    r"private placement|rettet|offering|\bipo\b|børsnotering|allocat|allokert|allott|loan|lån|lend|lent|forward|terminkontrakt|futures?\b|swap|"
    r"dividend|utbytte|gift|gave|arv\b|inherit|merger|fusjon|demerger|bonds?\b|obligasjon|convert|konverter|exercise|utøv|"
    r"vesting|vested|salary|gross pay|bruttoløn|medarbejder(?:aktie|obligation|ordning)|internal|intern\b|between .{0,40}companies|tender offer|tilbud|buy-?back|tilbakekjøp",
    re.IGNORECASE,
)
_SHARES = r"(?:[\w\-/&.’']+ ){0,6}?(?:[\w&.]+-)?(?:shares|share|aksjer|aksje|aktier|aktie|egenkapitalbevis|equity certificates|sdrs?|depositary receipts)"
_BOUGHT = re.compile(
    r"(?:purchased?|purchase of|acquired|acquisition of|bought|buys|buying|kjøpt|kjøpte|kjøp av|ervervet|erhvervet|købt|køb af)"
    rf"(?P<gap>[^.;]{{0,90}}?)\b(?P<shares>{NUMBER}) (?={_SHARES}\b)",
    re.IGNORECASE,
)
_PER_SHARE = re.compile(
    r"(?:average |gjennomsnittlig |gjennomsnitts|gennemsnitlig )?(?:share ?price|price|kurs|pris|at|for|til|av|of|à|a)[^\d;]{0,45}?"
    rf"(?:(?P<c1>{CURRENCY}) ?(?P<p1>{NUMBER})|(?P<p2>{NUMBER}),?-? ?(?P<c2>{CURRENCY})(?!\w))"
    # "til kurs 7,08", without a currency
    rf"|(?:kurs|snittkurs|gjennomsnittskurs|share price|average price)(?: (?:på|of|av))? (?P<p3>{NUMBER})",
    re.IGNORECASE,
)
UNNAMED = "Unnamed insider"
_NOT_A_NAME = re.compile(r"\b(?:isin|shares?|reason|name|related|position|status|issuer|a/s|holding a)\b|\d{3}", re.IGNORECASE)
_ATTACHED = re.compile(r"attach|enclosed|vedlagt|vedlegg|vedhæft|vedlagte", re.IGNORECASE)
_SOME_SHARES = re.compile(rf"(?:{NUMBER}) {_SHARES}\b|{CURRENCY} ?\d", re.IGNORECASE)
_TOTAL = re.compile(r"total|samlet|aggregate|altogether|tilsammen|amount|consideration", re.IGNORECASE)
_PER = re.compile(r"\s*(?:per|pr\.?|each)\b", re.IGNORECASE)
_NAME = re.compile(
    r"(?<![\w.])(?:[A-ZÆØÅÄÖÉÜ][\w’'\-]+|[A-ZÆØÅÄÖ]\.?)(?: (?:(?:von|van|de|der|af|av|den|la|dos|da) )?(?:[A-ZÆØÅÄÖÉÜ][\w’'\-]+|[A-ZÆØÅÄÖ]\.?(?!\w))){1,4}"
)
_LEGAL = re.compile(r"\b(?:AS|ASA|A/S|ApS|AB|Oyj|Oy|Plc|Ltd|Limited|Inc|LLC|Holding|Invest|Capital|Group|Bank|Corporation|SE|NV|KS|Holdings)\b")
_TITLE_WORDS = {
    "chief", "officer", "executive", "financial", "board", "director", "chair", "chairman", "member", "president", "vice",
    "ceo", "cfo", "coo", "cto", "evp", "svp", "group", "managing", "oslo", "børs", "stock", "exchange", "euronext", "nasdaq",
    "company", "announcement", "copenhagen", "norway", "mandatory", "notification", "trade", "trades", "primary", "insider",
    "primærinnsider", "meldepliktig", "handel", "the", "styreleder", "styremedlem", "directors", "management", "securities",
    "market", "abuse", "regulation", "manager", "operating", "head", "mr", "ms", "mrs", "dr", "on", "in", "senior", "deputy",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
    "york", "london", "parliament", "isin", "associated", "person", "persons", "european", "danish", "norwegian",
}


# Norwegian and Danish titles before a name: "Finansdirektør", "Konsernsjef".
_TITLE_ENDING = re.compile(r"(?:direktør|sjef|leder|medlem|formand|formann)$", re.IGNORECASE)


@dataclass(frozen=True)
class Notice:
    """One published notice."""

    company: str
    published: str  # ISO date
    title: str
    text: str
    language: str = "en"  # "no" and "da" write decimals with a comma
    currency: str | None = None  # what "kr" means here


@dataclass(frozen=True)
class FormTrade:
    """One trade in a form that was read field by field (``insider_forms.py``), as written there."""

    person: str
    position: str
    instrument: str
    nature: str
    shares: float | None  # None when the prices and volumes could not be read safely
    price: float | None
    currency: str | None
    day: str | None  # ISO date


_LOCAL_WORDS = re.compile(r"\b(?:og|av|af|aksjer|aktier|har|til|kurs)\b")
_ENGLISH_WORDS = re.compile(r"\b(?:and|of|shares|has|to|price)\b")


def looks_norwegian(text: str) -> bool:
    """Norwegian or Danish rather than English, which decides how "36.419" reads."""
    return len(_LOCAL_WORDS.findall(text)) > len(_ENGLISH_WORDS.findall(text))


def number(text: str, comma_decimals: bool = False) -> float | None:
    """"1,234.5", "1 234,5", "1.234.567" and "512,25" as numbers.

    A single separator before exactly three digits can be either; then the
    language decides ("36.419" is a price in English, 36419 in Norwegian).
    """
    cleaned = re.sub(r"[ \u00a0’']", "", text)
    marks = [mark for mark in cleaned if mark in ".,"]
    decimal: str | None
    if len(set(marks)) == 2:
        decimal = marks[-1]
    elif len(marks) == 1:
        after = len(cleaned) - cleaned.index(marks[0]) - 1
        decimal = marks[0] if after != 3 or marks[0] == ("," if comma_decimals else ".") else None
    else:
        decimal = None
    thousands = {".", ","} - {decimal}
    for mark in thousands:
        cleaned = cleaned.replace(mark, "")
    try:
        return float(cleaned.replace(",", "."))
    except ValueError:
        return None


def whole(text: str) -> float | None:
    """A number of shares: every separator groups thousands, except a trailing ".00"."""
    cleaned = re.sub(r"[.,]0{1,2}$", "", text.strip())
    digits = re.sub(r"\D", "", cleaned)
    return float(digits) if digits else None


def role_in(text: str) -> str:
    lowered = text.casefold()
    return next((role for words, role in ROLES if re.search(words, lowered)), "")


def purchases_from_notice(notice: Notice) -> list[Purchase]:
    """The purchases of shares in a notice; empty when there are none, or none that can be read safely."""
    found = _from_form(notice)
    return found if found is not None else _from_sentences(notice)


# --- The standard form --------------------------------------------------------

# A form is about one buyer; a notice can hold several, each starting with one of these lines.
_FORM_START = re.compile(
    r"Person subject to the notification|(?:Details of|Information on) the (?:person|reporting person)|Informasjon om primærinnsider",
    re.IGNORECASE,
)
_NATURE = re.compile(
    r"(?:Nature of (?:the )?transactions?|Transaksjonstype|Transaktionens art|Transaksjonens art)\s*:?\s*(?P<nature>[^\n]*)", re.IGNORECASE
)
_STOP = r"(?=\s*(?:\n|$|Position|Legal person|Issuer|Reason|LEI|\d\.))"
_FIELD_NAME = re.compile(rf"(?<!\w)(?:Full name|Fullt navn|Name|Navn)(?!\w)(?! of)\s*:?\s*(?P<value>[^\n]+?){_STOP}", re.IGNORECASE)
_FIELD_POSITION = re.compile(
    r"(?:Position|Stilling)(?: ?/ ?(?:status|title|rolle|stilling))?\s*:?\s*(?P<value>[^\n]+?)(?=\s*(?:\n|$|Name:|Issuer|b\)|Initial))", re.IGNORECASE
)
_LOT = (
    rf"Volume:?\s*(?P<volume>{NUMBER})[^\S\n]*(?:shares)?,?\s*LABEL:?\s*(?:(?P<c1>{CURRENCY}) ?)?"
    rf"(?P<price>{NUMBER})\s*(?P<c2>{CURRENCY}|Euro)?"
)
_AVERAGE = re.compile(_LOT.replace("LABEL", "(?:Volume weighted )?average price"), re.IGNORECASE)
_FILL = re.compile(_LOT.replace("LABEL", "(?:Unit )?price"), re.IGNORECASE)
_KRT = re.compile(rf"Gjennomsnittlig pris per enhet\s*:\s*(?P<price>{NUMBER})\s.*?Aggregert volum\s*:\s*(?P<volume>{NUMBER})", re.IGNORECASE | re.DOTALL)
_KRT_CURRENCY = re.compile(r"Valuta\s*:\s*([A-Z]{3})")
_AMOUNT = re.compile(rf"(?<!\w)(?P<c1>{CURRENCY})[:\s]{{0,3}}(?P<p1>{NUMBER})|(?P<p2>{NUMBER}) ?(?P<c2>{CURRENCY})(?!\w)", re.IGNORECASE)
_COUNT = re.compile(rf"(?<![\w.,-])(?P<count>{NUMBER})(?![\w.,-])")
_FORM_DATE = re.compile(r"(?:Transaction date|Date of (?:the )?transactions?|Angi dato|Dato for transaktionen)\s*:?\s*(?P<value>[^\n]{6,30})", re.IGNORECASE)
_BUY = re.compile(r"^\W*(?:market |share |on-market |open market )?(?:acquisition|acquired|purchase|buy|bought|kjøp|køb|erhverv)", re.IGNORECASE)
_LINKED = re.compile(r"linked to (?:a )?(?:stock|share) option|knyttet til utøvelse av et aksjeopsjonsprogram\? : Ja", re.IGNORECASE)
_OTHER_INSTRUMENT = re.compile(r"Instrument(?: type)?\s*:\s*(?!share\b|shares\b|aksje|equity)\w|Type of instrument:\s*(?!share|equity)\w", re.IGNORECASE)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def iso_day(text: str) -> str | None:
    """"2026-12-21", "21.12.2026", "8 December 2016" or "December 8, 2016" as an ISO date."""
    if match := re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
        year, month, day = map(int, match.groups())
    elif match := re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", text):
        day, month, year = map(int, match.groups())
    elif match := re.search(r"(\d{1,2})\.?(?:st|nd|rd|th)? ([A-Za-z]{3})[a-z]*,? (\d{4})", text):
        day, name, year = int(match[1]), match[2].lower(), int(match[3])
        month = _MONTHS.index(name) + 1 if name in _MONTHS else 0
    elif match := re.search(r"([A-Za-z]{3})[a-z]* (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", text):
        name, day, year = match[1].lower(), int(match[2]), int(match[3])
        month = _MONTHS.index(name) + 1 if name in _MONTHS else 0
    else:
        return None
    return f"{year:04d}-{month:02d}-{day:02d}" if 1 <= month <= 12 and 1 <= day <= 31 else None


def _currency(text: str | None, notice: Notice) -> str | None:
    if not text:
        return notice.currency
    lowered = text.lower()
    if lowered == "euro":
        return "EUR"
    return _CURRENCIES.get(lowered, text.upper()) or notice.currency


def _from_form(notice: Notice) -> list[Purchase] | None:
    """Purchases in the EU's standard form; None when the text isn't one that can be read."""
    starts = [match.start() for match in _FORM_START.finditer(notice.text)]
    # "Details of the person..." can be followed by "Information on the person": keep the first of each group.
    starts = [start for index, start in enumerate(starts) if not index or _NATURE.search(notice.text, starts[index - 1], start)]
    if not starts:
        return None
    purchases: list[Purchase] = []
    readable = False
    for start, end in zip(starts, [*starts[1:], len(notice.text)], strict=True):
        found = _form_purchases(notice, notice.text[start:end])
        readable = readable or found is not None
        purchases += found or []
    return purchases if readable else None


def _form_purchases(notice: Notice, form: str) -> list[Purchase] | None:
    natures = list(_NATURE.finditer(form))
    if not natures:
        return None
    head = form[:natures[0].start()]
    names = [match["value"].strip() for match in _FIELD_NAME.finditer(head)]
    positions = [match["value"].strip() for match in _FIELD_POSITION.finditer(head)]
    related = bool(re.search(r"Position\S*\s*:?\s*Closely|nærstående foretak\s*\n\s*1\.6", head, re.IGNORECASE))
    person = names[1] if related and len(names) > 1 else names[0] if names else ""
    if "," in person:  # "Rietbergen, George"
        person = " ".join(reversed([part.strip() for part in person.split(",", 1)]))
    purchases = []
    readable = False
    for index, match in enumerate(natures):
        end = natures[index + 1].start() if index + 1 < len(natures) else len(form)
        after = form[match.end():end]
        lot = _form_lot(after)
        if lot is None:
            continue
        readable = True
        shares, price, currency = lot
        person = person.strip(" |")
        described = form[natures[index - 1].end() if index else 0:match.start()][-400:]
        nature = match["nature"].strip() or after.strip().split("\n", 1)[0]
        if (
            not _BUY.match(nature) or _NOT_A_CHOICE.search(nature) or price <= 0 or not shares
            or _LINKED.search(described + after) or _OTHER_INSTRUMENT.search(described[-250:] + after[:120])
        ):
            continue
        dates = _FORM_DATE.findall(after) if "Transaction date" not in described else _FORM_DATE.findall(described)[-1:]
        trade = iso_day(dates[0]) if dates else None
        purchases.append(Purchase(
            issuer=notice.company, person=(person.title() if person.isupper() else person) if _is_name(person, notice.company) else UNNAMED,
            role=role_in(positions[-1]) if positions else "", published=notice.published,
            trade_date=min(trade or notice.published, notice.published), shares=shares, price=price,
            currency=_currency(currency, notice), related=related,
        ))
    return purchases if readable else None


def _is_name(person: str, company: str) -> bool:
    """Whether what a form gave as the person can be one, rather than the next line of the form or the company."""
    return bool(person) and not _NOT_A_NAME.search(person) and issuer_key(person) != issuer_key(company)


def _form_lot(after: str) -> tuple[float | None, float, str | None] | None:
    """Shares, price per share and currency of one trade in a form."""
    if match := _KRT.search(after):
        currency = _KRT_CURRENCY.search(after)
        return whole(match["volume"]), number(match["price"], comma_decimals=True) or 0.0, currency[1] if currency else None
    average = _AVERAGE.search(after)
    fills = [average] if average else list(_FILL.finditer(after))
    lots: list[tuple[float, float, str | None]] = []
    for fill in fills:
        volume, price = whole(fill["volume"]), number(fill["price"])
        if volume and price is not None:
            lots.append((volume, price, fill["c1"] or fill["c2"]))
    if lots and (average or lots[0][2]):
        total = sum(volume for volume, _, _ in lots)
        return total, sum(volume * price for volume, price, _ in lots) / total, lots[0][2]
    # The Danish form: amounts and numbers of shares in any order, a price per share, a total or both.
    part = re.split(r"Date of (?:the )?transaction|Dato for", after, maxsplit=1)[0]
    amounts: list[tuple[float, str | None]] = []
    for amount in _AMOUNT.finditer(part):
        value = number(amount["p1"] or amount["p2"])
        if value is not None:
            amounts.append((value, amount["c1"] or amount["c2"]))
    counts = [whole(match["count"]) for match in _COUNT.finditer(_AMOUNT.sub(" ", part))]
    shares = max((count for count in counts if count), default=None)
    if not amounts or not shares:
        return None
    highest, unit = max(amounts, key=lambda item: item[0])
    if any(value and abs(highest / shares / value - 1) < 0.1 for value, _ in amounts):
        return shares, highest / shares, unit
    return shares, highest, unit


def only_attached(text: str) -> bool:
    """Whether the notice says nothing itself and points to an attached form."""
    return bool(_ATTACHED.search(text)) and not _SOME_SHARES.search(text)


_SOLD = re.compile(r"\b(?:sells?|sold|sales?|salg|sælger|solgt|selger)\b", re.IGNORECASE)
_MAYBE_BOUGHT = re.compile(r"purchase|\b(?:buy|bought|køb|købt|kjøp|kjøpt)\b(?!-?back)|acqui|erhverv", re.IGNORECASE)


def only_sales(text: str) -> bool:
    """Whether the notice speaks of selling and not of buying."""
    return bool(_SOLD.search(text)) and not _MAYBE_BOUGHT.search(text)


def settle_price(purchase: Purchase, market_price: float | None) -> Purchase:
    """The price per share when a form gave the total in its place, told apart by the share's price."""
    if not purchase.price or not market_price or market_price <= 0:
        return purchase
    each = purchase.price / purchase.shares
    if abs(math.log(each / market_price)) < abs(math.log(purchase.price / market_price)):
        return replace(purchase, price=each)
    return purchase


# --- Forms read field by field --------------------------------------------------

# In the description of the instrument: something other than the company's shares.
_NOT_SHARES = re.compile(
    r"option|warrant|\brsu|\bpsu|restricted|performance|bond|obligation|\bnotes?\b|capital securit|future|swap|%", re.IGNORECASE
)
_CLOSE = re.compile(
    r"clos(?:e|ely)[ -]|associated (?:person|with)|related|owned|controlled|nærtstående|nær tilknytning|ejet|kontrolleret", re.IGNORECASE
)


_OWNER = re.compile(r"\s*(?:\([^)]*(?:\)|$)|(?:,|\b(?:owned|controlled|ejet|kontrolleret)\b).*)", re.IGNORECASE)
_SALE = re.compile(r"^\W*(?:sale|sell|sold|salg|transfer|afhænd)", re.IGNORECASE)


def purchases_from_forms(notice: Notice, trades: list[FormTrade]) -> tuple[list[Purchase], bool]:
    """The purchases of shares among a notice's trades, and whether some of it could not be read."""
    purchases = []
    missed = not trades
    sold = {trade.shares for trade in trades if _SALE.match(trade.nature) and trade.shares}
    for trade in trades:
        described = bool(re.search(r"[^\W\d_]{3}", trade.nature))
        if described and (
            not _BUY.match(trade.nature) or _NOT_A_CHOICE.search(trade.nature) or _NOT_SHARES.search(trade.instrument) or trade.price == 0
            or trade.shares in sold  # moved between an insider's own companies
        ):
            continue
        if not described or not trade.shares or not trade.price:
            missed = True
            continue
        person = _OWNER.sub("", trade.person)
        named = bool(person) and issuer_key(person) != issuer_key(notice.company)
        purchases.append(Purchase(
            issuer=notice.company, person=(person.title() if person.isupper() else person) if named else UNNAMED,
            role=role_in(trade.position), published=notice.published, trade_date=min(trade.day or notice.published, notice.published),
            shares=trade.shares, price=trade.price, currency=_currency(trade.currency, notice),
            related=bool(_LEGAL.search(person) or _CLOSE.search(trade.position)),
        ))
    return purchases, missed


# --- Sentences ------------------------------------------------------------------


def _sentences(text: str) -> list[str]:
    joined = " ".join(text.split())
    # A full stop ends a sentence only before a capital letter, and not after "Mr." or in "kr. 5".
    return re.split(r"(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\b[A-Z])(?<!\bkr)(?<!\bpr)(?<!\bNo)(?<!\bnr)[.;] (?=[A-ZÆØÅ])", joined)


def _person(sentence: str, company: str) -> tuple[str, bool]:
    """The insider named in the sentence, and whether someone close to them made the trade."""
    issuer = {word.casefold() for word in re.findall(r"\w+", company)}
    people: list[str] = []
    firms: list[str] = []
    for match in _NAME.finditer(sentence):
        words = match[0].split()
        while words and (words[0].casefold().strip(".") in _TITLE_WORDS or _TITLE_ENDING.search(words[0])):
            words.pop(0)
        while words and words[-1].casefold().strip(".") in _TITLE_WORDS:
            words.pop()
        plain = [word.casefold() for word in words]
        if len(words) < 2 or any(word in _TITLE_WORDS for word in plain) or plain[0] in issuer:
            continue
        name = " ".join(words)
        following = sentence[match.end():match.end() + 6]
        (firms if _LEGAL.search(name) or _LEGAL.match(following.strip()) else people).append(name)
    close = re.search(r"close(?:ly)? (?:associate|related)|related part|nærstående|controlled by|owned by|wife|husband|spouse|ektefelle|through (?:his|her)|gjennom|nærtstående", sentence, re.IGNORECASE)
    if people:
        return people[0], bool(close)
    if not firms:  # "Pareto AS" buying in Pareto Bank ASA
        firms = [m[0] for m in _NAME.finditer(sentence) if _LEGAL.search(m[0]) and issuer_key(m[0]) != issuer_key(company)]
    return (firms[0], True) if firms else ("", False)


def _from_sentences(notice: Notice) -> list[Purchase]:
    comma = notice.language in ("no", "da")
    purchases = []
    earlier = ""
    if _NOT_A_CHOICE.search(notice.title):
        return []
    sentences = _sentences(notice.text)
    for index, sentence in enumerate(sentences):
        following = sentences[index + 1] if index + 1 < len(sentences) else ""
        following = " " + following if re.search(r"\b(?:price|kurs|pris)", following[:120], re.IGNORECASE) else ""
        for match in _BOUGHT.finditer(sentence):
            if _NOT_A_CHOICE.search(sentence) or re.search(r"\b(?:sold|solgt|sell|sale)\b", match["gap"], re.IGNORECASE):
                break
            shares = whole(match["shares"])
            price, currency = _price((sentence + following)[match.end():match.end() + 260], shares, comma)
            if not shares or price is None:
                continue
            person, related = _person(sentence[:match.start()] or sentence, notice.company)
            if not person:
                person, related = _person(sentence, notice.company)
            if not person:
                person, related = _person(earlier[-300:], notice.company)
            if not person:
                continue
            context = sentence[:match.start()] + sentence[match.end():match.end() + 120]
            purchases.append(Purchase(
                issuer=notice.company, person=person, role=role_in(context) or role_in(earlier[-200:]),
                published=notice.published, trade_date=_trade_date(sentence, notice.published),
                shares=shares, price=price, currency=_currency(currency, notice), related=related,
            ))
        earlier += " " + sentence
    return purchases


def _price(text: str, shares: float | None, comma: bool) -> tuple[float | None, str | None]:
    """The price per share after "N shares": given as such, or worked out from the total."""
    total = None
    for match in _PER_SHARE.finditer(text):
        value = number(match["p1"] or match["p2"] or match["p3"], comma)
        currency = match["c1"] or match["c2"]
        if value is None or value <= 0:
            continue
        lead = text[max(0, match.start() - 25):match.end()]
        if _TOTAL.search(lead) and not _PER.match(text[match.end():]):
            total = total or (value, currency)
            continue
        return value, currency
    if total and shares:
        return total[0] / shares, total[1]
    return None, None


def _trade_date(sentence: str, published: str) -> str:
    found = iso_day(sentence)
    # A date far from the publication day belongs to something else in the sentence.
    return found if found and published[:4] <= str(int(found[:4]) + 1) and found <= published and found >= _month_before(published) else published


def _month_before(day: str) -> str:
    year, month = int(day[:4]), int(day[5:7]) - 1
    return f"{year if month else year - 1:04d}-{month or 12:02d}-01"
