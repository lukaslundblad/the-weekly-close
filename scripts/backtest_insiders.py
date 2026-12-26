"""Backtest the insider score on Finansinspektionen's register and Yahoo's prices (live network).

    uv run python scripts/backtest_insiders.py fetch    # FI's register since July 2016 (about 30 minutes)
    uv run python scripts/backtest_insiders.py prices   # daily prices from Yahoo for every company found
    uv run python scripts/backtest_insiders.py run      # the result tables, as Markdown

Downloads are kept in output/backtest/, so a stopped run picks up where it was.

The question: published research ranks some insider purchases above others
(several insiders at once, a CFO or CEO, a large amount, a share far below its
high, a small company). Does a score built on that pick better purchases on
the Swedish market? The answer so far is no, so the report and the alert show
the facts and no score; see docs/insider-signals.md.

How it tests: every day a company has a new insider purchase published, the
purchases of the last 30 days are scored using only what was known that evening. The trade starts at the next day's
open, and the return is measured over 1 to 120 trading days, minus

- the market (OMXSPI), and
- peers: the average share of about the same turnover over the same days,
  among all companies in the test. This also removes most of the bias from
  Yahoo having no prices for many delisted companies.

A company counts once per 30 days in each group, at the first day it
qualifies. "No purchase" is the same companies on random days, which should
come out near zero. Weights are judged on 2016-2021; 2022 onwards is the check.
"""
import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, UTC
from pathlib import Path

import numpy as np
import pandas as pd

from weekly_close.fi_registers import (
    CLUSTER_MIN_PEOPLE,
    COL_INSTRUMENT_TYPE,
    COL_NATURE,
    INSIDER_EXPORT_CAP,
    INSIDER_EXPORT_URL,
    INSIDER_WINDOW_DAYS,
    Purchase,
    _get,
    decode_export,
    drop_joint_purchases,
    issuer_key,
    merge_same_day,
    parse_insider_export,
    person_key,
    purchase_from_row,
)
from weekly_close.report.insiders import total_sek

CACHE = Path("output/backtest")
FIRST_DAY = date(2016, 7, 1)
CHECK_FROM = "2022-01-01"  # earlier events judge the weights, later ones only check them
HORIZONS = (1, 5, 20, 60, 120)  # trading days
MARKET = "^OMXSPI"
MIN_TURNOVER_SEK = 100_000  # a share traded less than this per day can't be bought at its quoted price
CLIP = 1.0  # a single return counts as at most +100%, so one data error can't carry a group
YAHOO = "https://query1.finance.yahoo.com"


# --- The score under test ------------------------------------------------

# Points for the most telling role among the buyers (names from ``fi_registers.ROLE_NAMES``).
ROLE_POINTS = {
    "CFO": 2.0,
    "CEO": 1.5,
    "Deputy CEO": 1.0,
    "Senior executive": 1.0,
    "Chair": 1.0,
    "Board member": 0.5,
    "Deputy board member": 0.5,
    "Employee representative": 0.5,
}
OTHER_ROLE_POINTS = 0.25  # an unknown role, or only a relative or company of the insider

LARGE_SEK, MEDIUM_SEK = 2_000_000, 500_000

DEEP_FALL, FALL = 0.40, 0.25  # below the 52-week high
SMALL_TURNOVER_SEK = 10_000_000  # traded per day; stands in for company size

STRONG_POINTS, WATCH_POINTS = 7.0, 4.0


@dataclass(frozen=True)
class InsiderScore:
    """Points for one company's purchases in the window."""

    points: float
    parts: dict[str, float]  # points per factor
    people: int
    top_role: str  # the most telling role among the buyers; "" when unknown
    value_sek: float | None  # None: no purchase had a price in a known currency
    below_high: float | None  # a fraction: 0.3 is 30% below the 52-week high

    @property
    def level(self) -> str:
        """"strong", "watch" or "" (too little to stand out)."""
        if self.points >= STRONG_POINTS:
            return "strong"
        return "watch" if self.points >= WATCH_POINTS else ""


def _role_points(purchase: Purchase) -> float:
    return OTHER_ROLE_POINTS if purchase.related else ROLE_POINTS.get(purchase.role, OTHER_ROLE_POINTS)


def routine_buyer(person: str, day: str, history: Iterable[Purchase]) -> bool:
    """Whether ``person`` bought in the same calendar month in each of the three years before ``day``.

    Such habits (a yearly bonus put into shares) say little about the company.
    """
    bought = date.fromisoformat(day)
    months = {(p.trade_date[:7]) for p in history if person_key(p.person) == person_key(person)}
    return all(f"{bought.year - back}-{bought.month:02d}" in months for back in (1, 2, 3))


def score_buying(
    purchases: list[Purchase],
    price: float | None = None,
    high: float | None = None,
    daily_turnover_sek: float | None = None,
    history: Iterable[Purchase] | None = None,
) -> InsiderScore | None:
    """The score of one company's purchases in the window; None without any.

    ``price`` and ``high`` (52-week) give the fall from the high, and
    ``daily_turnover_sek`` the size of the company. A missing input scores
    nothing. ``history`` is the company's earlier purchases, for spotting
    yearly habits; without it nobody counts as a routine buyer.
    """
    if not purchases:
        return None
    parts: dict[str, float] = {}
    people = len({person_key(p.person) for p in purchases})
    parts["cluster"] = 4.0 if people >= 3 else 2.0 if people >= CLUSTER_MIN_PEOPLE else 0.0

    top = max(purchases, key=_role_points)
    parts["role"] = _role_points(top)

    value_sek = total_sek(purchases)
    parts["size"] = 0.0 if value_sek is None else 2.0 if value_sek >= LARGE_SEK else 1.0 if value_sek >= MEDIUM_SEK else 0.0

    if history is not None:
        earlier = list(history)
        parts["habit"] = -2.0 if all(routine_buyer(p.person, p.trade_date, earlier) for p in purchases) else 1.0

    below = 1 - price / high if price and high and high > 0 else None
    parts["fall"] = 0.0 if below is None else 2.0 if below >= DEEP_FALL else 1.0 if below >= FALL else 0.0
    parts["small"] = 1.0 if daily_turnover_sek is not None and daily_turnover_sek < SMALL_TURNOVER_SEK else 0.0
    return InsiderScore(
        points=sum(parts.values()),
        parts=parts,
        people=people,
        top_role=top.role,
        value_sek=value_sek,
        below_high=None if below is None else max(below, 0.0),
    )


# --- Finansinspektionen ---------------------------------------------------


def fetch_register(start: date, end: date) -> None:
    """FI's export for the range into the cache, split in half while it hits the row cap."""
    path = CACHE / "fi" / f"{start}_{end}.csv"
    if not path.exists():
        query = {
            "SearchFunctionType": "Insyn",
            "Publiceringsdatum.From": start.isoformat(),
            "Publiceringsdatum.To": end.isoformat(),
            "button": "export",
        }
        for attempt in range(4):
            data = _get(INSIDER_EXPORT_URL, query)
            if data is not None:
                break
            time.sleep(5 * (attempt + 1))
        else:
            sys.exit(f"Finansinspektionen did not answer for {start} to {end}; run fetch again to continue.")
        path.write_bytes(data)
        time.sleep(0.6)
    if start < end and len(parse_insider_export(decode_export(path.read_bytes()))) >= INSIDER_EXPORT_CAP:
        middle = start + (end - start) // 2
        fetch_register(start, middle)
        fetch_register(middle + timedelta(days=1), end)


def fetch_all(last: date) -> None:
    (CACHE / "fi").mkdir(parents=True, exist_ok=True)
    day = FIRST_DAY
    while day <= last:
        end = min(day + timedelta(days=6), last)
        fetch_register(day, end)
        day = end + timedelta(days=1)


# Words in an instrument's name (Swedish source text) that mean it is not a share:
# warrants, options, subscription rights, paid subscribed shares or units, convertibles, bonds.
NOT_SHARES = re.compile(r"option|warrant|\bto\s?\d|\bbta|\bbtu|teckningsr|uniträtt|konvertibel|convertible|obligation|bond", re.I)


def with_instrument_type(row: dict[str, str]) -> dict[str, str]:
    """FI's older rows have no instrument type: count one as a share unless its name says otherwise."""
    if not row.get(COL_INSTRUMENT_TYPE) and not NOT_SHARES.search(row.get("Instrumentnamn", "")):
        return {**row, COL_INSTRUMENT_TYPE: "Aktie"}
    return row


def load_rows() -> list[dict[str, str]]:
    """Every register row in the cache once, capped answers left out (their halves are there too)."""
    unique = {}
    for path in sorted((CACHE / "fi").glob("*.csv")):
        rows = parse_insider_export(decode_export(path.read_bytes()))
        start, end = path.stem.split("_")
        if len(rows) >= INSIDER_EXPORT_CAP and start != end:
            continue
        seen_here = defaultdict(int)
        for row in rows:
            key = tuple(row.values())
            seen_here[key] += 1  # equal fills within one report are real
            unique[(key, seen_here[key])] = with_instrument_type(row)
    return list(unique.values())


# --- Yahoo ----------------------------------------------------------------


def _yahoo_json(path: str, params: dict[str, str]) -> dict | None:
    url = f"{YAHOO}{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 404):  # an unknown share, or no prices in the period
                return None
            time.sleep(10 * (attempt + 1))
        except OSError:
            time.sleep(5 * (attempt + 1))
    return None


def _search(query: str) -> list[dict] | None:
    """Yahoo's Stockholm matches for an ISIN or a name; None when Yahoo did not answer."""
    answer = _yahoo_json("/v1/finance/search", {"q": query, "quotesCount": "8", "newsCount": "0"})
    time.sleep(0.25)
    if answer is None:
        return None
    return [q for q in answer.get("quotes", []) if str(q.get("symbol", "")).endswith(".ST")]


def find_symbols(shares: dict[str, set[str]]) -> dict[str, str | None]:
    """Yahoo's Stockholm symbol per ISIN (None: Yahoo has none); ``shares`` is each ISIN's issuer names.

    Yahoo only knows current ISINs, and a split gives a new one, so an ISIN
    without a match is looked up by company name, which has to be the same.
    """
    path = CACHE / "symbols.json"
    symbols = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for isin, issuers in shares.items():
        if isin in symbols:
            continue
        quotes = _search(isin)
        if quotes == []:
            for issuer in sorted(issuers):
                matches = _search(re.sub(r"\s*\(publ\)", "", issuer))
                if matches is None:  # no answer: left out of the file, so the next run asks again
                    quotes = None
                    break
                quotes = [
                    q for q in matches
                    if issuer_key(issuer) in (issuer_key(q.get("longname")), issuer_key(q.get("shortname")))
                ]
                if quotes:
                    break
        if quotes is not None:
            symbols[isin] = quotes[0]["symbol"] if quotes else None
            path.write_text(json.dumps(symbols, indent=1), encoding="utf-8")
    return symbols


def fetch_prices(symbol: str, since: int = 2015) -> None:
    """Daily open, close and volume since June of a year, adjusted for splits but not dividends (like the index)."""
    path = CACHE / "prices" / f"{symbol}.csv"
    if path.exists():
        return
    start = int(datetime(since, 6, 1, tzinfo=UTC).timestamp())
    answer = _yahoo_json(
        f"/v8/finance/chart/{urllib.parse.quote(symbol)}",
        {"period1": str(start), "period2": str(int(time.time())), "interval": "1d", "events": "split"},
    )
    result = ((answer or {}).get("chart", {}).get("result") or [None])[0]
    if not result or not result.get("timestamp"):
        return
    quote = result["indicators"]["quote"][0]
    offset = result["meta"].get("gmtoffset", 3600)
    days = [datetime.fromtimestamp(t + offset, UTC).date().isoformat() for t in result["timestamp"]]
    frame = pd.DataFrame({"open": quote["open"], "close": quote["close"], "volume": quote["volume"]}, index=days)
    frame["split"] = 1.0
    for split in result.get("events", {}).get("splits", {}).values():
        day = datetime.fromtimestamp(split["date"] + offset, UTC).date().isoformat()
        if split.get("denominator") and split.get("numerator"):
            frame.loc[frame.index == day, "split"] = split["numerator"] / split["denominator"]
    frame = frame[~frame.index.duplicated(keep="last")].dropna(subset=["close"])
    frame.to_csv(path, index_label="day")
    time.sleep(0.25)


# --- The test -------------------------------------------------------------


class Prices:
    """Every share's prices on the market's trading days."""

    def __init__(self) -> None:
        frames = {p.stem: pd.read_csv(p, index_col="day") for p in sorted((CACHE / "prices").glob("*.csv"))}
        market = frames.pop(MARKET)
        self.days = list(market.index)
        self.position = {day: i for i, day in enumerate(self.days)}
        self.names = list(frames)
        self.column = {name: i for i, name in enumerate(self.names)}

        def table(field: str) -> np.ndarray:
            return np.column_stack([frames[n][field].reindex(self.days).to_numpy(float) for n in self.names])

        self.close, self.open = table("close"), table("open")
        self.open = np.where(self.open > 0, self.open, np.nan)
        filled = pd.DataFrame(self.close).ffill(limit=5)
        self.last = filled.to_numpy()
        self.high = filled.rolling(250, min_periods=120).max().to_numpy()
        turnover = pd.DataFrame(self.close * table("volume")).fillna(0)
        self.turnover = turnover.rolling(60, min_periods=40).median().to_numpy()
        market_close = market["close"].ffill().to_numpy(float)
        self.market_close = market_close
        market_open = market["open"].to_numpy(float)
        self.market_open = np.where(market_open > 0, market_open, np.roll(market_close, 1))
        self._peers: dict[tuple[int, int], np.ndarray] = {}

    def next_day(self, day: str) -> int | None:
        """The first trading day after ``day``."""
        index = np.searchsorted(self.days, day, side="right")
        return int(index) if index < len(self.days) else None

    def returns(self, entry: int, horizon: int) -> np.ndarray:
        """Every share's return from the open on ``entry`` to the close ``horizon`` days in."""
        end = entry + horizon - 1
        if end >= len(self.days):
            return np.full(len(self.names), np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.minimum(self.last[end] / self.open[entry] - 1, CLIP)

    def tradeable(self, entry: int) -> np.ndarray:
        return self.turnover[entry - 1] >= MIN_TURNOVER_SEK

    def peer_return(self, column: int, entry: int, horizon: int) -> float:
        """The average return of the shares in the same third by turnover over the same days."""
        if (entry, horizon) not in self._peers:
            turnover = np.where(self.tradeable(entry), self.turnover[entry - 1], np.nan)
            group = np.full(len(turnover), -1)
            known = ~np.isnan(turnover)
            cuts = np.nanquantile(turnover[known], [1 / 3, 2 / 3])
            group[known] = np.searchsorted(cuts, turnover[known])
            returns = self.returns(entry, horizon)
            means = np.array([np.nanmean(returns[group == g]) for g in range(3)])
            self._peers[(entry, horizon)] = np.where(group >= 0, means[group], np.nan)
        return float(self._peers[(entry, horizon)][column])

    def market_return(self, entry: int, horizon: int) -> float:
        end = entry + horizon - 1
        return float(self.market_close[end] / self.market_open[entry] - 1) if end < len(self.days) else math.nan


def company_events(rows: list[dict[str, str]], symbols: dict[str, str | None], prices: Prices, window: int) -> pd.DataFrame:
    """One line per company and publication day with a new purchase: its score and what followed."""
    # A company's share classes count together, as in the report, at the price of the most traded one.
    by_company = defaultdict(set)
    for row in rows:
        symbol = symbols.get(row.get("ISIN", ""))
        if symbol in prices.column:
            by_company[issuer_key(row["Emittent"])].add(symbol)
    main_symbol = {
        company: max(found, key=lambda s: np.nan_to_num(np.nanmean(prices.turnover[:, prices.column[s]])))
        for company, found in by_company.items()
    }

    purchases, sales = defaultdict(list), defaultdict(list)
    for row in rows:
        symbol = main_symbol.get(issuer_key(row["Emittent"])) if row.get("ISIN") else None
        if symbol not in prices.column:
            continue
        purchase = purchase_from_row(row)
        if purchase is not None:
            purchases[symbol].append(purchase)
            continue
        if row[COL_NATURE].casefold() == "avyttring":  # a sale, read like a purchase
            sale = purchase_from_row({**row, COL_NATURE: "Förvärv"})
            if sale is not None:
                sales[symbol].append(sale)

    events = []
    for symbol, found in purchases.items():
        own = drop_joint_purchases(found)
        column = prices.column[symbol]
        own.sort(key=lambda p: p.published)
        for day in sorted({p.published for p in own}):
            entry = prices.next_day(day)
            if entry is None or entry < 1:
                continue
            turnover = prices.turnover[entry - 1, column]
            if not turnover >= MIN_TURNOVER_SEK or np.isnan(prices.open[entry, column]):
                continue
            since = (date.fromisoformat(day) - timedelta(days=window - 1)).isoformat()
            recent = merge_same_day([p for p in own if since <= p.published <= day])
            price, high = prices.last[entry - 1, column], prices.high[entry - 1, column]
            score = score_buying(
                recent,
                price=None if np.isnan(price) else float(price),
                high=None if np.isnan(high) else float(high),
                daily_turnover_sek=float(turnover),
                history=[p for p in own if p.published < since],
            )
            buyers = {person_key(p.person) for p in recent}
            sellers = {person_key(s.person) for s in sales[symbol] if since <= s.published <= day} - buyers
            event = {
                "symbol": symbol, "day": day, "points": score.points, "level": score.level or "other",
                "people": score.people, "top_role": score.top_role, "value_sek": score.value_sek,
                "below_high": score.below_high, "turnover": turnover, "sellers": len(sellers),
                "related_only": all(p.related for p in recent), "habit": score.parts["habit"] < 0,
            }
            for horizon in HORIZONS:
                own_return = prices.returns(entry, horizon)[column]
                event[f"market_{horizon}"] = own_return - prices.market_return(entry, horizon)
                event[f"peers_{horizon}"] = own_return - prices.peer_return(column, entry, horizon)
            events.append(event)
    return pd.DataFrame(events)


def once_per_window(events: pd.DataFrame, days: int = 30) -> pd.DataFrame:
    """Keep a company's first event, then nothing until ``days`` later, so one spell counts once."""
    keep, last = [], {}
    for index, row in events.sort_values("day").iterrows():
        day = date.fromisoformat(row["day"])
        if row["symbol"] not in last or (day - last[row["symbol"]]).days >= days:
            keep.append(index)
            last[row["symbol"]] = day
    return events.loc[keep]


def t_value(values: pd.Series, days: pd.Series, horizon: int) -> float:
    """The mean over its standard error, for returns that overlap in time.

    Events in the same month move together, and so do those in nearby months
    when returns are measured over several (Newey-West, with months as units).
    """
    sums = (values - values.mean()).groupby(pd.PeriodIndex(days, freq="M")).sum()
    sums = sums.reindex(pd.period_range(sums.index.min(), sums.index.max(), freq="M"), fill_value=0.0).to_numpy()
    lags = math.ceil(horizon / 21)
    variance = (sums**2).sum() + 2 * sum(
        (1 - lag / (lags + 1)) * (sums[lag:] * sums[:-lag]).sum() for lag in range(1, lags + 1) if lag < len(sums)
    )
    return float(values.mean() / (math.sqrt(variance) / len(values))) if variance > 0 else math.nan


def cell(events: pd.DataFrame, column: str) -> str:
    """The mean and its t-value."""
    found = events[["day", column]].dropna()
    if len(found) < 10:
        return "too few"
    return f"{found[column].mean() * 100:+.1f}% (t {t_value(found[column], found['day'], int(column.split('_')[1])):.1f})"


def table(title: str, groups: dict[str, pd.DataFrame], measure: str = "peers") -> None:
    print(f"\n**{title}** (against {'peers' if measure == 'peers' else 'OMXSPI'})\n")
    print("| Group | Events | " + " | ".join(f"{h} days" for h in HORIZONS) + " | Median, 60 days | Beat, 60 days |")
    print("|---|---|" + "---|" * (len(HORIZONS) + 2))
    for name, events in groups.items():
        events = once_per_window(events) if len(events) else events
        if not len(events):
            print(f"| {name} | 0 |" + " |" * (len(HORIZONS) + 2))
            continue
        middle = events[f"{measure}_60"].dropna()
        cells = [cell(events, f"{measure}_{h}") for h in HORIZONS]
        print(f"| {name} | {len(events)} | " + " | ".join(cells)
              + f" | {middle.median() * 100:+.1f}% | {(middle > 0).mean() * 100:.0f}% |")


def random_days(events: pd.DataFrame, prices: Prices) -> pd.DataFrame:
    """As many events as there were, for the same companies in the same years but on random days."""
    generator = np.random.default_rng(1)
    lines = []
    for symbol, day in zip(events["symbol"], events["day"], strict=True):
        year = [i for i in (np.searchsorted(prices.days, f"{day[:4]}-01-01"), np.searchsorted(prices.days, f"{day[:4]}-12-31"))]
        entry, column = int(generator.integers(max(year[0], 1), max(year[1], year[0] + 1, 2))), prices.column[symbol]
        if entry >= len(prices.days) or not prices.turnover[entry - 1, column] >= MIN_TURNOVER_SEK:
            continue
        line = {"symbol": symbol, "day": prices.days[entry - 1]}
        for horizon in HORIZONS:
            own_return = prices.returns(entry, horizon)[column]
            line[f"market_{horizon}"] = own_return - prices.market_return(entry, horizon)
            line[f"peers_{horizon}"] = own_return - prices.peer_return(column, entry, horizon)
        lines.append(line)
    return pd.DataFrame(lines)


def report(events: pd.DataFrame, prices: Prices) -> None:
    periods = {"2016-2021": events[events["day"] < CHECK_FROM], "2022 onwards": events[events["day"] >= CHECK_FROM]}
    for period, part in periods.items():
        print(f"\n## {period}")
        levels = {name: part[part["level"] == name] for name in ("strong", "watch", "other")}
        table("Score levels", levels, "market")
        table("Score levels", levels)
        table("Each factor alone", {
            "No purchase (random days)": random_days(part, prices),
            "Any purchase": part,
            "1 insider": part[part["people"] == 1],
            "2 insiders": part[part["people"] == 2],
            "3 or more insiders": part[part["people"] >= 3],
            "CFO bought": part[part["top_role"] == "CFO"],
            "CEO bought (no CFO)": part[part["top_role"] == "CEO"],
            "Board only": part[part["top_role"].isin(["Board member", "Deputy board member"])],
            "Relative or own company only": part[part["related_only"]],
            "Under 0.1 MSEK": part[part["value_sek"] < 100_000],
            "Under 0.5 MSEK": part[part["value_sek"] < 500_000],
            "2 MSEK or more": part[part["value_sek"] >= 2_000_000],
            "Yearly habit": part[part["habit"]],
            "Within 25% of the high": part[part["below_high"] < 0.25],
            "25-40% below": part[(part["below_high"] >= 0.25) & (part["below_high"] < 0.40)],
            "40% or more below": part[part["below_high"] >= 0.40],
            "Under 1 MSEK traded a day": part[part["turnover"] < 1e6],
            "1-10 MSEK": part[(part["turnover"] >= 1e6) & (part["turnover"] < 1e7)],
            "10 MSEK or more": part[part["turnover"] >= 1e7],
            "Others sold too": part[part["sellers"] > 0],
        })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("fetch", "prices", "run"))
    parser.add_argument("--window", type=int, default=INSIDER_WINDOW_DAYS, help="days of purchases scored together")
    parser.add_argument("--until", type=date.fromisoformat, default=date.today(), help="last publication day to fetch")
    args = parser.parse_args()

    if args.step == "fetch":
        fetch_all(args.until)
        return
    rows = load_rows()
    shares = defaultdict(set)
    for row in rows:
        if row.get("ISIN") and purchase_from_row(row) is not None:
            shares[row["ISIN"]].add(row["Emittent"])
    if args.step == "prices":
        (CACHE / "prices").mkdir(parents=True, exist_ok=True)
        found = find_symbols(shares)
        symbols = sorted({symbol for symbol in found.values() if symbol})
        for symbol in [MARKET, *symbols]:
            fetch_prices(symbol)
        print(f"{len(shares)} share classes in the register, {len(symbols)} found on Yahoo, "
              f"{len(list((CACHE / 'prices').glob('*.csv')))} price files")
        return
    symbols = json.loads((CACHE / "symbols.json").read_text(encoding="utf-8"))
    prices = Prices()
    events = company_events(rows, symbols, prices, args.window)
    events.to_csv(CACHE / f"events_{args.window}.csv", index=False)
    print(f"{len(rows)} register rows, {len(prices.names)} shares with prices, {len(events)} days with new purchases, "
          f"purchases scored over {args.window} days")
    report(events, prices)


if __name__ == "__main__":
    main()
