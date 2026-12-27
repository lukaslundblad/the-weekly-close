"""Beginner mode's "what this means" lines: rules, not a language model.

Each function turns one number into a short plain sentence, using the stock's
own figures and, where it helps, the middle of the watchlist. Bands (low,
typical, high) are fixed and documented here, so every line is predictable
and testable. Facts and context only, never a call to buy or sell. Risk
comes first, since that is what beginners most often misread.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median

from weekly_close.report.context import range_position
from weekly_close.report.dividends import SAME, buybacks, may_be_currency
from weekly_close.report.model import StockSnapshot, WeeklyReport
from weekly_close.sectors import classify

# Audiences the renderers know. "beginner" adds the lines below and a word list.
AUDIENCES = ("standard", "beginner")
# A watchlist comparison needs at least this many stocks with the number.
MIN_PEERS = 3

# The top or bottom fifth of the 52-week range counts as "near" it.
RANGE_EDGE = 0.2
# Bands, as (upper bound, wording). The last band has no upper bound.
VOLATILITY_BANDS = (
    (0.20, "calm for a single stock. The value of your shares tends to change slowly"),
    (0.35, "about normal for a single stock. The value of your shares can rise or fall noticeably in a few weeks"),
    (math.inf, "bumpy. The value of your shares can change a lot in a few weeks"),
)
PE_BANDS = ((10, "low: the market expects little growth, or sees risks"),
            (25, "in the usual range"),
            (math.inf, "high: buyers expect strong growth, or last year's profit was unusually low"))
EV_EBIT_BANDS = ((8, "low"), (15, "in the usual range"), (math.inf, "high"))


@dataclass(frozen=True)
class Explanation:
    term: str  # glossary key
    text: str  # plain sentence(s), no Markdown


@dataclass(frozen=True)
class Peers:
    """Watchlist middles, for "the middle of your watchlist is ..." comparisons."""

    pe_ratio: float | None = None
    ev_to_ebit: float | None = None


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _middle(values) -> float | None:
    numbers = [v for v in (_number(x) for x in values) if v is not None and v > 0]
    return median(numbers) if len(numbers) >= MIN_PEERS else None


def peers_of(report: WeeklyReport) -> Peers:
    stocks = [s for s in report.stocks if s.has_prices]
    return Peers(
        pe_ratio=_middle(s.metrics.pe_ratio for s in stocks),
        ev_to_ebit=_middle(s.metrics.ev_to_ebit for s in stocks),
    )


def _band(value: float, bands) -> str:
    for upper, words in bands:
        if value < upper:
            return words
    return bands[-1][1]


def money_word(currency: str | None) -> str:
    """"kr" for Swedish kronor, else the currency code."""
    return "kr" if currency in (None, "SEK") else currency


def _pct(value: float, digits: int = 0) -> str:
    return f"{abs(value) * 100:.{digits}f}%"


def _amount(value: float) -> str:
    return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.2f}".rstrip("0").rstrip(".")


def volatility_line(volatility) -> str | None:
    v = _number(volatility)
    if v is None or v <= 0:
        return None
    return f"The price swings about {_pct(v)} a year, which is {_band(v, VOLATILITY_BANDS)}."


def drawdown_line(drawdown) -> str | None:
    d = _number(drawdown)
    if d is None:
        return None
    if d > -0.005:
        return "The price has not fallen from a high in the last six months."
    return (f"At its worst in the last six months, the price was {_pct(d)} below its earlier high. "
            "Someone who bought at that high would have been down that much.")


def range_line(close, low, high, currency: str | None) -> str | None:
    position = range_position(close, low, high)
    if position is None:
        return None
    if position >= 1 - RANGE_EDGE:
        where = "Near the top of its yearly range."
    elif position <= RANGE_EDGE:
        where = "Near the bottom of its yearly range."
    else:
        where = "In the middle part of its yearly range."
    unit = money_word(currency)
    return (f"{where} The price is {_amount(float(close))} {unit}; over the past year it went as low as "
            f"{_amount(float(low))} {unit} and as high as {_amount(float(high))} {unit}.")


def beta_line(beta) -> str | None:
    b = _number(beta)
    if b is None:
        return None
    return f"When the whole market moves 1%, this share has tended to move about {b:.1f}%."


def pe_line(pe, currency: str | None, middle: float | None = None, investment_company: bool = False) -> str | None:
    p = _number(pe)
    if p is None or p <= 0:
        return None
    unit = money_word(currency)
    if investment_company:
        return (f"You pay {p:.1f} {unit} for every 1 {unit} the company earned over the last year, but its profit is "
                "mostly how much the shares it owns went up. That changes a lot from year to year, so this number says little.")
    text = (f"You pay {p:.1f} {unit} for every 1 {unit} the company earned over the last year. "
            f"That is {_band(p, PE_BANDS)}.")
    if middle is not None:
        text += f" The middle of your watchlist is {middle:.1f}."
    return text


def ev_ebit_line(ev_ebit, middle: float | None = None) -> str | None:
    e = _number(ev_ebit)
    if e is None or e <= 0:
        return None
    text = (f"Buying the whole company, debts included, would cost {e:.1f} years of its current operating "
            f"profit. That is {_band(e, EV_EBIT_BANDS)}.")
    if middle is not None:
        text += f" The middle of your watchlist is {middle:.1f}."
    return text


def dividend_line(dividend_yield, currency: str | None, dividends=None) -> str | None:
    y = _number(dividend_yield)
    if y is None or y <= 0:
        return None
    unit = money_word(currency)
    text = f"For every 100 {unit} of shares, the company paid about {y * 100:.1f} {unit} in dividends over the last year"
    if dividends is None or len(dividends.years) < 2:
        return text + "."
    before, after = dividends.years[-2], dividends.years[-1]
    if not after.amount or not before.amount:
        return text + "."
    moved = after.amount / before.amount - 1
    if abs(moved) < SAME:
        return f"{text}: {_amount(after.amount)} {unit} a share, the same as the year before."
    return (f"{text}: {_amount(after.amount)} {unit} a share, {'up' if moved > 0 else 'down'} from "
            f"{_amount(before.amount)} {unit} the year before{', which may be the exchange rate' if may_be_currency(dividends) else ''}.")


def buyback_line(dividends, currency: str | None) -> str | None:
    if (share := buybacks(dividends)) is None:
        return None
    unit = money_word(currency)
    return (f"For every 100 {unit} of shares, the company also spent about {share * 100:.1f} {unit} on buying back its own "
            f"in {dividends.buybacks_year}. Fewer shares make each one a larger part of the company.")


def momentum_line(momentum) -> str | None:
    m = _number(momentum)
    if m is None:
        return None
    verb = "rose" if m >= 0 else "fell"
    return (f"From a year ago to a month ago the price {verb} {_pct(m)}. "
            "Trends like this have tended to last for a while, but they can turn quickly.")


def roic_line(roic, currency: str | None = None) -> str | None:
    r = _number(roic)
    if r is None:
        return None
    if r <= 0:
        return "The business made no profit on the money invested in it last year."
    comparison = ("above the 8 to 10% that money usually costs, so growth adds value"
                  if r >= 0.10 else "below the 8 to 10% that money usually costs" if r < 0.08
                  else "about what money usually costs")
    unit = money_word(currency)
    return (f"For every 100 {unit} invested in the business, it earned about {r * 100:.0f} {unit} last year: "
            f"{comparison}.")


def margin_line(margin, change, currency: str | None = None) -> str | None:
    m = _number(margin)
    if m is None:
        return None
    unit = money_word(currency)
    text = f"Of every 100 {unit} in sales, about {m * 100:.0f} {unit} was left as operating profit last year"
    c = _number(change)
    if c is not None and abs(c) >= 0.002:
        text += f", {'up' if c > 0 else 'down'} from about {(m - c) * 100:.0f} {unit} the year before"
    return text + "."


def short_line(short_interest) -> str | None:
    if short_interest is None:
        return None
    p = _number(short_interest.percent)
    if p is None:
        return "Few or no investors are betting on a fall (no reported positions of 0.1% or more)."
    text = f"{p * 100:.1f}% of the shares are borrowed and sold by investors who profit if the price falls"
    c = _number(short_interest.change)
    if c is not None and abs(c) >= 0.001:
        text += f", {'up' if c > 0 else 'down'} from {(p - c) * 100:.1f}% last week"
    return text + "."


def insider_line(buying) -> str | None:
    if buying is None or not buying.purchases:
        return None
    if buying.cluster:
        return (f"{buying.people} different people who run the company bought shares with their own money in the "
                f"last {buying.window_days} days. Insiders buying tends to say more than insiders selling.")
    return (f"Someone who runs the company bought shares with their own money in the last "
            f"{buying.window_days} days. Insiders buying tends to say more than insiders selling.")


def explain_stock(stock: StockSnapshot, peers: Peers | None = None) -> list[Explanation]:
    """The stock's plain lines, risk first. Empty for a stock without prices."""
    if not stock.has_prices:
        return []
    peers = peers or Peers()
    m = stock.metrics
    candidates = [
        ("volatility", volatility_line(m.volatility)),
        ("max_drawdown", drawdown_line(m.max_drawdown)),
        ("range_52w", range_line(stock.last_close, m.fifty_two_week_low, m.fifty_two_week_high, stock.currency)),
        ("beta", beta_line(m.beta)),
        ("short_interest", short_line(stock.short_interest)),
        ("pe_ratio", pe_line(m.pe_ratio, stock.currency, peers.pe_ratio, classify(stock.ticker, None, None) == "investment")),
        ("ev_to_ebit", ev_ebit_line(m.ev_to_ebit, peers.ev_to_ebit)),
        ("dividend_yield", dividend_line(m.dividend_yield, stock.currency, stock.dividends)),
        ("buybacks", buyback_line(stock.dividends, stock.currency)),
        ("roic", roic_line(m.roic, stock.currency)),
        ("operating_margin", margin_line(m.operating_margin, m.operating_margin_change, stock.currency)),
        ("momentum_12_1", momentum_line(m.momentum_12_1)),
        ("cluster_buy" if stock.insider_buying and stock.insider_buying.cluster else "insider_purchases",
         insider_line(stock.insider_buying)),
    ]
    return [Explanation(term, text) for term, text in candidates if text]


def explain_report(report: WeeklyReport) -> dict[str, list[Explanation]]:
    """Plain lines for every stock, by ticker."""
    peers = peers_of(report)
    return {stock.ticker: explain_stock(stock, peers) for stock in report.stocks}


def terms_used(explanations: dict[str, list[Explanation]], always: tuple[str, ...] = ()) -> list[str]:
    """Glossary keys in first-use order, each once: the edition explains a word once."""
    seen: dict[str, None] = dict.fromkeys(always)
    for lines in explanations.values():
        for line in lines:
            seen.setdefault(line.term, None)
    return list(seen)
