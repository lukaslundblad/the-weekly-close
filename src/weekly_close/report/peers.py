"""A stock against similar companies, in words and as table columns (pure functions).

The sentence looks only at price: the stock's P/E, EV/EBITDA or price to book
against the middle of the others. It says higher or lower, never expensive or
cheap: a company that earns more on its sales or grows faster is often priced
higher for that reason, so those numbers stand next to it.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from weekly_close.report.model import PeerCompany, PeerComparison

MIN_PEERS = 3
# Within this share of the middle counts as about the same price.
SAME = 0.10
# Margins and growth this close are the same thing said twice.
SAME_POINTS = 0.005


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    percent: bool = False
    decimals: int = 1


PE = Column("pe_ratio", "P/E")
EV_EBITDA = Column("ev_to_ebitda", "EV/EBITDA")
PRICE_TO_BOOK = Column("price_to_book", "Price to book", decimals=2)
MARGIN = Column("operating_margin", "Operating margin", percent=True)
GROWTH = Column("sales_growth", "Sales growth", percent=True)
EQUITY_RETURN = Column("return_on_equity", "Return on equity", percent=True)

# What a company is priced on, and what may explain it, by kind. An investment
# company's profit is mostly its shares rising, so its P/E says little; banks
# and insurers have no meaningful EV/EBITDA, and a car maker's includes the loans
# of its customers.
PRICE_COLUMNS = {
    "investment": (PRICE_TO_BOOK,),
    "financial": (PE, PRICE_TO_BOOK),
    "cars": (PE, PRICE_TO_BOOK),
    "bank": (PE, PRICE_TO_BOOK),
    "property": (PE, PRICE_TO_BOOK),
}
OTHER_COLUMNS = {
    "investment": (),
    "financial": (EQUITY_RETURN,),
    "bank": (EQUITY_RETURN,),
    "property": (EQUITY_RETURN,),
}


def _middle(comparison: PeerComparison, column: Column) -> float | None:
    values = [value for company in comparison.companies if (value := getattr(company, column.key)) is not None]
    return median(values) if len(values) >= MIN_PEERS else None


def _compared(comparison: PeerComparison, columns: tuple[Column, ...]) -> list[tuple[Column, float, float]]:
    """(column, the stock's value, the middle of the others) where both are known."""
    found = []
    for column in columns:
        own, middle = getattr(comparison.own, column.key), _middle(comparison, column)
        if own is not None and middle is not None:
            found.append((column, own, middle))
    return found


def price_columns(comparison: PeerComparison) -> tuple[Column, ...]:
    return PRICE_COLUMNS.get(comparison.kind, (PE, EV_EBITDA))


def columns(comparison: PeerComparison) -> list[Column]:
    """The table's columns: those that at least one company has."""
    everyone = [comparison.own, *comparison.companies]
    wanted = price_columns(comparison) + OTHER_COLUMNS.get(comparison.kind, (MARGIN, GROWTH))
    return [column for column in wanted if any(getattr(company, column.key) is not None for company in everyone)]


def _text(column: Column, value: float) -> str:
    return f"{value * 100:.1f}%" if column.percent else f"{value:.{column.decimals}f}"


def value_text(company: PeerCompany, column: Column) -> str:
    value = getattr(company, column.key)
    return "–" if value is None else _text(column, value)


def middle_text(comparison: PeerComparison, column: Column) -> str:
    value = _middle(comparison, column)
    return "–" if value is None else _text(column, value)


def _side(own: float, middle: float) -> str:
    moved = own / middle - 1
    return "higher" if moved > SAME else "lower" if moved < -SAME else "about the same"


def _label(column: Column) -> str:
    """The label inside a sentence: "price to book", but "P/E" and "EV/EBITDA"."""
    return column.label if "/" in column.label else column.label.lower()


def _against(pairs: list[tuple[Column, float, float]]) -> str:
    return ", ".join(f"{_label(column)} {_text(column, own)} against {_text(column, middle)}" for column, own, middle in pairs)


def price_line(comparison: PeerComparison, short: bool = False) -> str:
    """How the stock is priced against the middle of the others; "" when nothing can be compared.

    "Priced higher than similar companies: P/E 26.3 against 23.1, EV/EBITDA 16.7 against 14.9.", or, when the
    measures disagree, "Against similar companies: higher on P/E (35.2 against 15.4), about the same on EV/EBITDA
    (9.9 against 10.4)." ``short`` leaves out "similar companies", for use under a heading that says it.
    """
    pairs = [pair for pair in _compared(comparison, price_columns(comparison)) if pair[2] > 0]
    if not pairs:
        return ""
    sides = [_side(own, middle) for _, own, middle in pairs]
    if len(set(sides)) == 1:
        than = "as" if sides[0] == "about the same" else "than"
        others = "" if short else f" {than} similar companies"
        return f"Priced {sides[0]}{others}: {_against(pairs)}."
    parts = [
        f"{side} on {_label(column)} ({_text(column, own)} against {_text(column, middle)})"
        for side, (column, own, middle) in zip(sides, pairs, strict=True)
    ]
    text = ", ".join(parts)
    return f"{text[0].upper()}{text[1:]}." if short else f"Against similar companies: {text}."


def business_line(comparison: PeerComparison) -> str:
    """The margin and growth next to the price: "Operating margin 20.9% against 16.4%, ..."; "" without any."""
    rest = tuple(column for column in columns(comparison) if column.percent)
    pairs = _compared(comparison, rest)
    if not pairs:
        return ""
    text = ", ".join(
        f"{_label(column)} about the same ({_text(column, own)})" if abs(own - middle) < SAME_POINTS
        else _against([(column, own, middle)])
        for column, own, middle in pairs
    )
    return f"{text[0].upper()}{text[1:]}."
