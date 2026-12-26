"""Search for a way to pick out strong insider purchases that survives a fair test.

    uv run python scripts/research_insiders.py features                       # one line per company and day
    uv run python scripts/research_insiders.py choose                         # every rule on 2016-2021
    uv run python scripts/research_insiders.py check                          # the chosen ones on 2022 onwards
    uv run python scripts/research_insiders.py controls                       # is it the insider, or the kind of share?
    uv run --with scikit-learn python scripts/research_insiders.py models     # let a model weigh everything

Needs the downloads of ``backtest_insiders.py`` (its fetch and prices steps).

Trying many rules on the same data makes some look good by luck, so the way
to judge them was fixed before any was run:

- Rules are compared on 2016-2021 only. The measure is the return over 60
  trading days from the next day's open, minus *matched peers*: the average
  share in the same third by turnover and the same third by price change over
  six months. Matching on the price change matters, because rising shares
  tend to go on rising whether or not an insider buys.
- A rule goes on to the check with t of 2 or more on 2016-2021. With this many
  rules, about one in forty gets there by luck alone.
- It holds up when, on 2022 onwards, it again has t of 2 or more, is still
  positive after trading costs, and beats purchases in general.
"""
import argparse
import json
import math
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd
from backtest_insiders import (
    CACHE,
    CHECK_FROM,
    MIN_TURNOVER_SEK,
    Prices,
    load_rows,
    once_per_window,
    t_value,
)

from weekly_close.fi_registers import COL_NATURE, drop_joint_purchases, issuer_key, person_key, purchase_from_row
from weekly_close.report.insiders import SEK_PER_UNIT

HORIZONS = (5, 20, 60, 120)
MAIN = 60
CHOOSE_UNTIL = "2021-10-01"  # the 60 days after an event must also be over before the check period starts
# Buying and selling again, by turnover per day: a rough guess at spread and fees.
COSTS = ((10e6, 0.005), (1e6, 0.015), (0.0, 0.03))
MANAGERS = {"CEO", "CFO", "Deputy CEO", "Senior executive"}


class MatchedPrices(Prices):
    """Prices with the average return of shares alike in turnover and six-month price change."""

    def __init__(self) -> None:
        super().__init__()
        self.half_year = pd.DataFrame(self.last).pct_change(125, fill_method=None).to_numpy()
        self._groups: dict[int, np.ndarray] = {}
        self._matched: dict[tuple[int, int], np.ndarray] = {}

    def groups(self, entry: int) -> np.ndarray:
        """Each share's group 0-8 on the evening before ``entry``; -1 when it can't be placed."""
        if entry not in self._groups:
            turnover, change = self.turnover[entry - 1], self.half_year[entry - 1]
            known = (turnover >= MIN_TURNOVER_SEK) & ~np.isnan(change)
            group = np.full(len(turnover), -1)
            size = np.searchsorted(np.quantile(turnover[known], [1 / 3, 2 / 3]), turnover[known])
            trend = np.zeros(known.sum(), int)
            for third in range(3):
                inside = size == third
                cuts = np.quantile(change[known][inside], [1 / 3, 2 / 3])
                trend[inside] = np.searchsorted(cuts, change[known][inside])
            group[known] = size * 3 + trend
            self._groups[entry] = group
        return self._groups[entry]

    def matched_return(self, column: int, entry: int, horizon: int) -> float:
        """Average return of the share's group over the same days, the share itself left out."""
        group = self.groups(entry)
        if (entry, horizon) not in self._matched:
            returns = self.returns(entry, horizon)
            has = ~np.isnan(returns) & (group >= 0)
            sums = np.bincount(group[has], returns[has], minlength=9)
            counts = np.bincount(group[has], minlength=9)
            self._matched[(entry, horizon)] = np.stack([sums, counts])
        if group[column] < 0:
            return math.nan
        total, count = self._matched[(entry, horizon)][:, group[column]]
        own = self.returns(entry, horizon)[column]
        if not np.isnan(own):
            total, count = total - own, count - 1
        return float(total / count) if count >= 5 else math.nan


def _sek(p) -> float:
    return (p.value or 0.0) * SEK_PER_UNIT.get(p.currency, 0.0)


def _day(text: str) -> date:
    return date.fromisoformat(text)


def trades_by_company(prices: Prices) -> tuple[dict, dict]:
    """Purchases (with whether they were made off the exchange) and sales per symbol."""
    rows = load_rows()
    symbols = json.loads((CACHE / "symbols.json").read_text(encoding="utf-8"))
    listings = defaultdict(set)
    for row in rows:
        symbol = symbols.get(row.get("ISIN", ""))
        if symbol in prices.column:
            listings[issuer_key(row["Emittent"])].add(symbol)
    traded = np.nan_to_num(prices.turnover).mean(axis=0)
    symbol_of = {name: max(found, key=lambda s: traded[prices.column[s]]) for name, found in listings.items()}
    buys, sales = defaultdict(list), defaultdict(list)
    for row in rows:
        symbol = symbol_of.get(issuer_key(row["Emittent"])) if row.get("ISIN") else None
        if symbol is None:
            continue
        purchase = purchase_from_row(row)
        if purchase is not None:
            off_market = row.get("Handelsplats", "").casefold().startswith("utanför")  # "outside a trading venue"
            buys[symbol].append((purchase, off_market))
        elif row[COL_NATURE].casefold() == "avyttring":  # a sale, read like a purchase
            sale = purchase_from_row({**row, COL_NATURE: "Förvärv"})
            if sale is not None:
                sales[symbol].append(sale)
    for symbol, own in buys.items():
        kept = {id(p) for p in drop_joint_purchases([p for p, _ in own])}
        buys[symbol] = [(p, off_market) for p, off_market in own if id(p) in kept]
    return buys, sales


def company_features(
    symbol: str, own: list, sold: list, prices: MatchedPrices, currency: str = "SEK", first_year: int = 2016
) -> list[dict]:
    """What was known each evening the company had a new purchase published, and what followed."""
    column = prices.column[symbol]
    own = sorted(own, key=lambda item: item[0].published)
    by_person = defaultdict(list)
    for p, _ in own:
        by_person[person_key(p.person)].append(p)
    sold_by = defaultdict(list)
    for s in sold:
        sold_by[person_key(s.person)].append(s.published)
    past: dict[str, float] = {}  # publication day -> what followed over 60 days, once known

    lines = []
    close = prices.last[:, column]
    for day in sorted({p.published for p, _ in own}):
        entry = prices.next_day(day)
        if entry is None or entry < 260:
            continue
        turnover = prices.turnover[entry - 1, column]
        if not turnover >= MIN_TURNOVER_SEK or np.isnan(prices.open[entry, column]):
            continue

        def since(days: int, day: str = day) -> str:
            return (_day(day) - timedelta(days=days)).isoformat()

        today = [p for p, _ in own if p.published == day]
        month = [(p, off) for p, off in own if since(29) <= p.published <= day]
        buyers = {person_key(p.person) for p in today}
        everyone = {person_key(p.person) for p, _ in month}
        week = {person_key(p.person) for p, _ in month if p.published >= since(6)}
        managers = {p.role for p, _ in month if not p.related and p.role in MANAGERS}
        value, value_today = sum(_sek(p) for p, _ in month), sum(_sek(p) for p in today)
        earlier = {b: [p for p in by_person[b] if p.published < day] for b in buyers}

        def bought_between(buyer: str, first: str, last: str, earlier=earlier) -> bool:
            return any(first <= p.published <= last for p in earlier[buyer])

        usual = [_sek(p) for b in buyers for p in earlier[b]]
        # Track record: how this company's shares did after these buyers' earlier purchases, if 60 days are over.
        done = prices.days[entry - 1 - MAIN]
        record = [past[d] for b in buyers for d in {p.published for p in earlier[b]} if d in past and d < done]
        paid = [p.price for p in today if p.price and p.currency == currency]
        last = close[entry - 1]
        with np.errstate(invalid="ignore", divide="ignore"):
            daily = close[entry - 11:entry] / close[entry - 12:entry - 1] - 1
        high = prices.high[entry - 1, column]
        line = {
            "symbol": symbol, "day": day, "turnover": turnover,
            "people": len(everyone), "people_week": len(week),
            "cfo": "CFO" in managers, "ceo": "CEO" in managers, "managers": len(managers),
            "chair": any(p.role == "Chair" and not p.related for p, _ in month),
            "board_only": all(p.role in ("Board member", "Deputy board member") for p, _ in month),
            "in_person": any(not p.related for p in today),
            "on_exchange": any(not off for p, off in month if p.published == day),
            "value": value, "value_today": value_today, "value_to_turnover": value / turnover,
            "size_to_usual": value_today / np.median(usual) if len(usual) >= 3 and np.median(usual) > 0 else np.nan,
            "quiet_year": not any(since(365) <= p.published < since(29) for p, _ in own) and day >= f"{first_year + 1}-07-01",
            "first_time": any(not earlier[b] for b in buyers) and day >= f"{first_year + 2}-07-01",
            "isolated": all(not bought_between(b, since(120), since(1)) for b in buyers),
            "sequence": any(
                bought_between(b, since(60), since(30)) and bought_between(b, since(90), since(60)) for b in buyers
            ),
            "turned_buyer": any(since(365) <= s < day for b in buyers for s in sold_by[b]),
            "sellers": len({k for k, days in sold_by.items() if k not in everyone and any(since(89) <= s <= day for s in days)}),
            "record": float(np.mean(record)) if len(record) >= 3 else np.nan,
            "below_high": 1 - last / high if high > 0 else np.nan,
            "half_year": prices.half_year[entry - 1, column],
            "month_change": last / close[entry - 22] - 1,
            "week_change": last / close[entry - 6] - 1,
            "worst_day": np.nanmin(daily) if not np.isnan(daily).all() else np.nan,
            "best_day": np.nanmax(daily) if not np.isnan(daily).all() else np.nan,
            "price_to_paid": last / np.median(paid) - 1 if paid else np.nan,
            "delay": min((_day(p.published) - _day(p.trade_date)).days for p in today),
        }
        for horizon in HORIZONS:
            own_return = prices.returns(entry, horizon)[column]
            line[f"r{horizon}"] = own_return - prices.matched_return(column, entry, horizon)
        if not np.isnan(line[f"r{MAIN}"]):
            past[day] = line[f"r{MAIN}"]
        lines.append(line)
    return lines


def build_features() -> None:
    prices = MatchedPrices()
    buys, sales = trades_by_company(prices)
    lines = [line for symbol, own in buys.items() for line in company_features(symbol, own, sales[symbol], prices)]
    events = pd.DataFrame(lines).sort_values(["day", "symbol"])
    events.to_csv(CACHE / "features.csv", index=False)
    print(f"{len(events)} company days with a new purchase, {events['symbol'].nunique()} companies")


# Every rule tried, written down before any was run.
RULES = {
    "Any purchase": lambda e: e["people"] >= 1,
    # Who
    "CFO bought": lambda e: e["cfo"],
    "CEO bought": lambda e: e["ceo"],
    "CEO and CFO both bought": lambda e: e["ceo"] & e["cfo"],
    "Two or more kinds of managers": lambda e: e["managers"] >= 2,
    "Chair bought": lambda e: e["chair"],
    "Board members only": lambda e: e["board_only"],
    "Insider in person, not a relative or company": lambda e: e["in_person"],
    # How many
    "2+ insiders in a week": lambda e: e["people_week"] >= 2,
    "3+ insiders in a week": lambda e: e["people_week"] >= 3,
    "3+ insiders in a month": lambda e: e["people"] >= 3,
    "5+ insiders in a month": lambda e: e["people"] >= 5,
    # How much
    "5 MSEK or more": lambda e: e["value"] >= 5e6,
    "More than a day's trading in the share": lambda e: e["value_to_turnover"] >= 1,
    "Three times the buyer's usual amount": lambda e: e["size_to_usual"] >= 3,
    "Under 100,000 SEK": lambda e: e["value"] < 1e5,
    # Pattern over time
    "First insider purchase in a year": lambda e: e["quiet_year"],
    "Buyer's first purchase ever": lambda e: e["first_time"],
    "Buyer had not bought for four months": lambda e: e["isolated"],
    "Buyer buys month after month": lambda e: e["sequence"],
    "Buyer sold within the last year": lambda e: e["turned_buyer"],
    "No other insider sold in three months": lambda e: e["sellers"] == 0,
    # Track record
    "Buyer's earlier purchases did well": lambda e: e["record"] > 0,
    "Buyer's earlier purchases did very well (+5%)": lambda e: e["record"] > 0.05,
    # Price
    "Within 10% of the high": lambda e: e["below_high"] < 0.10,
    "40% or more below the high": lambda e: e["below_high"] >= 0.40,
    "Up over six months": lambda e: e["half_year"] > 0,
    "Fell 10% or more in a month": lambda e: e["month_change"] <= -0.10,
    "Fell 20% or more in a month": lambda e: e["month_change"] <= -0.20,
    "Rose 10% or more in a month": lambda e: e["month_change"] >= 0.10,
    "Up over six months, down over the month": lambda e: (e["half_year"] > 0) & (e["month_change"] < 0),
    "Price is below what the insider paid": lambda e: e["price_to_paid"] < -0.02,
    # News around it (large one-day moves stand in for reports and warnings)
    "After a one-day fall of 8% or more": lambda e: e["worst_day"] <= -0.08,
    "After a one-day rise of 8% or more": lambda e: e["best_day"] >= 0.08,
    # The company and the filing
    "Thinly traded (under 1 MSEK a day)": lambda e: e["turnover"] < 1e6,
    "Well traded (10 MSEK a day or more)": lambda e: e["turnover"] >= 1e7,
    "Bought on the exchange": lambda e: e["on_exchange"],
    "Published within a day": lambda e: e["delay"] <= 1,
    # Combinations with a reason behind them
    "CEO or CFO, after a 10% fall in a month": lambda e: (e["ceo"] | e["cfo"]) & (e["month_change"] <= -0.10),
    "2+ insiders in a week, after a one-day fall": lambda e: (e["people_week"] >= 2) & (e["worst_day"] <= -0.08),
    "2+ insiders in a week, up over six months": lambda e: (e["people_week"] >= 2) & (e["half_year"] > 0),
    "2+ insiders in a week, on the exchange, no sellers": lambda e: (e["people_week"] >= 2) & e["on_exchange"] & (e["sellers"] == 0),
    "CEO or CFO, large for the share, on the exchange": lambda e: (e["ceo"] | e["cfo"]) & (e["value_to_turnover"] >= 1) & e["on_exchange"],
    "First in a year, by a manager": lambda e: e["quiet_year"] & (e["managers"] >= 1),
    "First in a year, up over six months": lambda e: e["quiet_year"] & (e["half_year"] > 0),
    "Good record, on the exchange": lambda e: (e["record"] > 0) & e["on_exchange"],
}


def load_events() -> pd.DataFrame:
    events = pd.read_csv(CACHE / "features.csv")
    events["cost"] = np.select([events["turnover"] >= COSTS[0][0], events["turnover"] >= COSTS[1][0]],
                               [COSTS[0][1], COSTS[1][1]], COSTS[2][1])
    return events


def measure(events: pd.DataFrame) -> dict:
    """The rule's events, each company once per 30 days."""
    events = once_per_window(events)
    result = {"events": len(events)}
    for horizon in HORIZONS:
        found = events[["day", f"r{horizon}"]].dropna()
        result[f"mean{horizon}"] = found[f"r{horizon}"].mean() if len(found) else np.nan
        result[f"t{horizon}"] = t_value(found[f"r{horizon}"], found["day"], horizon) if len(found) >= 30 else np.nan
    main = events[f"r{MAIN}"].dropna()
    result["net"] = (events[f"r{MAIN}"] - events["cost"]).mean()
    result["median"], result["beat"] = main.median(), (main > 0).mean()
    return result


def show(results: dict[str, dict]) -> None:
    print("| Rule | Events | 5 days | 20 days | 60 days | t, 60 days | 120 days | After costs, 60 days | Median | Beat peers |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for name, r in results.items():
        print(f"| {name} | {r['events']} | {r['mean5']:+.1%} | {r['mean20']:+.1%} | {r['mean60']:+.1%} | {r['t60']:.1f} "
              f"| {r['mean120']:+.1%} | {r['net']:+.1%} | {r['median']:+.1%} | {r['beat']:.0%} |")


def choose() -> None:
    events = load_events()
    events = events[events["day"] < CHOOSE_UNTIL]
    results = {name: measure(events[rule(events).astype(bool)]) for name, rule in RULES.items()}
    ranked = dict(sorted(results.items(), key=lambda item: -np.nan_to_num(item[1]["t60"], nan=-99)))
    print(f"\n## {len(RULES) - 1} rules on purchases before {CHOOSE_UNTIL}, best first\n")
    show(ranked)
    chosen = [name for name, r in ranked.items() if r["t60"] >= 2 and name != "Any purchase"]
    (CACHE / "chosen.json").write_text(json.dumps(chosen, indent=1), encoding="utf-8")
    print(f"\nGo on to the check: {', '.join(chosen) or 'none'}")


def check() -> None:
    chosen = json.loads((CACHE / "chosen.json").read_text(encoding="utf-8"))
    events = load_events()
    events = events[events["day"] >= CHECK_FROM]
    print(f"\n## The chosen rules from {CHECK_FROM}\n")
    show({name: measure(events[RULES[name](events).astype(bool)]) for name in ["Any purchase", *chosen]})


def controls() -> None:
    """For rules that describe the share rather than the insider: what did shares like that do anyway?

    Compares each purchase with every share of about the same turnover for
    which the same description held that evening, bought by insiders or not.
    """
    prices = MatchedPrices()
    with np.errstate(invalid="ignore", divide="ignore"):
        near_high = 1 - prices.last / prices.high < 0.10
        kinds = {
            "Within 10% of the high": near_high,
            "Thinly traded (under 1 MSEK a day)": prices.turnover < 1e6,
            "Up over six months": prices.half_year > 0,
        }
    events = load_events()
    results = {}
    for name, holds in kinds.items():
        chosen = events[RULES[name](events).astype(bool)].copy()
        cache: dict[tuple[int, int, int], float] = {}
        for horizon in HORIZONS:
            values = []
            for symbol, day, matched in zip(chosen["symbol"], chosen["day"], chosen[f"r{horizon}"], strict=True):
                entry, column = prices.next_day(day), prices.column[symbol]
                size = prices.groups(entry)[column] // 3
                if size < 0 or np.isnan(matched):
                    values.append(np.nan)
                    continue
                returns = prices.returns(entry, horizon)
                if (entry, horizon, size) not in cache:
                    alike = holds[entry - 1] & (prices.groups(entry) // 3 == size)
                    cache[(entry, horizon, size)] = np.nanmean(returns[alike]) if alike.sum() >= 5 else np.nan
                values.append(returns[column] - cache[(entry, horizon, size)])
            chosen[f"r{horizon}"] = values
        for period, part in (("2016-2021", chosen[chosen["day"] < "2021-10-01"]), ("2022 on", chosen[chosen["day"] >= CHECK_FROM])):
            results[f"{name}, {period}"] = measure(part)
    print("\n## Against all shares of the same kind\n")
    show(results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("features", "choose", "check", "controls", "models"))
    parser.add_argument("--since", default=CHECK_FROM, help="models: judge only purchases from this day (YYYY-MM-DD)")
    args = parser.parse_args()
    step = args.step
    if step == "models":
        from research_models import models

        models(load_events(), args.since)
        return
    {"features": build_features, "choose": choose, "check": check, "controls": controls}[step]()


if __name__ == "__main__":
    main()
