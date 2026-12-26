"""One company's insider purchases as the report and the daily alert show them.

Turns the register's purchases into ``InsiderBuying`` (who, how much, how the
price stands) and words them. Facts only, no score: a score built on published
research did not pick better purchases when tested on Swedish data
(``docs/insider-signals.md``).
"""
from __future__ import annotations

from datetime import date, timedelta

from weekly_close.fi_registers import INSIDER_WINDOW_DAYS, InsiderSummary, Purchase, merge_same_day
from weekly_close.insider_notices import settle_price
from weekly_close.report.formatting import format_compact
from weekly_close.report.model import InsiderBuying, InsiderPurchase

# Purchases shown per stock (the counts and the amount use all of them).
PURCHASES_SHOWN = 5
# A purchase published in the last seven days is this week's news; older ones are background.
NEW_DAYS = 7
# Smaller falls from the 52-week high are everyday and not worth a sentence.
FALL_SHOWN = 0.10
# Roles that go in the summary sentence, with their article.
_TOP_ROLES = {"CFO": "the CFO", "CEO": "the CEO", "Deputy CEO": "the deputy CEO", "Chair": "the chair"}
# Rough kronor per unit, for adding up purchases in different currencies.
SEK_PER_UNIT = {"SEK": 1.0, "EUR": 11.0, "USD": 10.0, "GBP": 13.0, "CHF": 12.0, "CAD": 7.0, "NOK": 1.0, "DKK": 1.5}


def total_sek(purchases: list[Purchase]) -> float | None:
    """What the purchases add up to in kronor, roughly; None when no price is known."""
    values = [p.value * SEK_PER_UNIT[p.currency] for p in purchases if p.value is not None and p.currency in SEK_PER_UNIT]
    return sum(values) if values else None


def top_role(purchases: list[Purchase]) -> str:
    """The first of CFO, CEO, deputy CEO and chair who bought in person; "" for anyone else."""
    roles = {p.role for p in purchases if not p.related}
    return next((role for role in _TOP_ROLES if role in roles), "")


def _shown(p: Purchase) -> InsiderPurchase:
    return InsiderPurchase(
        day=p.trade_date,
        person=p.person,
        role=p.role,
        shares=p.shares,
        price=p.price,
        currency=p.currency,
        value=p.value,
        published=p.published,
        related=p.related,
    )


def insider_buying(
    summary: InsiderSummary | None,
    today: date,
    price: float | None = None,
    high: float | None = None,
    closes: dict[str, float] | None = None,
    source: str = "Finansinspektionen",
) -> InsiderBuying | None:
    """The company's purchases in the window; None without any.

    ``closes`` (ISO day to close) gives the change since the first purchase
    was published, counted from that day's close. ``source`` is where the
    purchases were published.
    """
    if summary is None or not summary.purchases:
        return None
    # A Danish announcement can give the total where the price per share belongs.
    purchases = summary.purchases
    if any(p.source_id for p in purchases):
        purchases = merge_same_day([settle_price(p, price) for p in purchases])
    newest = sorted(purchases, key=lambda p: (p.trade_date, p.published), reverse=True)
    first = min(p.published for p in purchases)
    before = [close for day, close in sorted((closes or {}).items()) if day <= first]
    since = price / before[-1] - 1 if price and before and before[-1] else None
    below = max(1 - price / high, 0.0) if price and high and high > 0 else None
    new_from = (today - timedelta(days=NEW_DAYS - 1)).isoformat()
    return InsiderBuying(
        purchases=[_shown(p) for p in newest[:PURCHASES_SHOWN]],
        people=summary.people,
        cluster=summary.cluster,
        window_days=INSIDER_WINDOW_DAYS,
        count=len(purchases),
        value_sek=total_sek(purchases),
        top_role=top_role(purchases),
        below_high=below,
        since_published=since,
        is_new=any(p.published >= new_from for p in purchases),
        source=source,
    )


def buyers_text(buying: InsiderBuying) -> str:
    """"3 insiders, including the CFO, bought shares for 2.4M SEK in the last 30 days"."""
    who = "1 insider" if buying.people == 1 else f"{buying.people} insiders"
    role = _TOP_ROLES.get(buying.top_role)
    if role and buying.people == 1:
        who = role[0].upper() + role[1:]
    elif role:
        who += f", including {role},"
    amount = f" for {format_compact(buying.value_sek, 'SEK')}" if buying.value_sek is not None else ""
    return f"{who} bought shares{amount} in the last {buying.window_days} days"


def price_text(buying: InsiderBuying) -> str:
    """How the price stands, "" when nothing is known: "The price is 35% below its 52-week high.\""""
    parts = []
    if buying.below_high is not None and buying.below_high >= FALL_SHOWN:
        parts.append(f"is {buying.below_high * 100:.0f}% below its 52-week high")
    if buying.since_published is not None:
        change = round(buying.since_published * 100, 1)
        moved = "has not moved" if change == 0 else f"has {'risen' if change > 0 else 'fallen'} {abs(change):.1f}%"
        parts.append(f"{moved} since the first of these purchases was published")
    return f"The price {' and '.join(parts)}." if parts else ""


def buying_text(buying: InsiderBuying) -> str:
    """The purchases in one or two sentences."""
    return f"{buyers_text(buying)}. {price_text(buying)}".strip()
