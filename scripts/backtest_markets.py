"""The Swedish insider research, repeated on Norway, Denmark, Finland and the US.

    uv run python scripts/backtest_markets.py purchases            # read the Nordic notices into purchases
    uv run python scripts/backtest_markets.py purchases us --us FOLDER   # the CSVs of us_register.py
    uv run python scripts/backtest_markets.py prices oslo          # daily prices from Yahoo
    uv run python scripts/backtest_markets.py features oslo        # one line per company and day
    uv run python scripts/backtest_markets.py results oslo         # the rules, on both periods
    uv run --with scikit-learn python scripts/backtest_markets.py models oslo
    uv run --with scikit-learn python scripts/backtest_markets.py transfer oslo   # what Sweden taught, tried here

Needs the downloads of ``nordic_register.py`` or ``us_register.py``. Each
market gets a folder in ``output/backtest/``. Rules, returns and matched
peers are those of ``research_insiders.py``; only the periods differ for the
US, where the data goes back to 2006.
"""
import argparse
import csv
import json
import math
import random
import re
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import backtest_insiders as swedish
import numpy as np
import pandas as pd
import research_insiders as research
from nordic_register import load_lists, load_texts

from weekly_close.fi_registers import Purchase, drop_joint_purchases, issuer_key
from weekly_close.insider_notices import Notice, looks_norwegian, purchases_from_notice, settle_price
from weekly_close.nordic_insiders import nasdaq_body

ROOT = Path("output/backtest")
FIELDS = ("company", "symbol", "published", "trade_date", "person", "role", "related", "shares", "price", "currency")


@dataclass(frozen=True)
class Market:
    index: str  # Yahoo's symbol for the market index
    suffix: str
    currency: str
    sek: float  # one unit of the currency in SEK, roughly, for the turnover limits
    first_year: int = 2016  # of the purchases
    choose_until: str = "2021-10-01"
    check_from: str = "2022-01-01"


MARKETS = {
    "oslo": Market("OSEBX.OL", ".OL", "NOK", 1.0),
    "copenhagen": Market("^OMXCGI", ".CO", "DKK", 1.5),
    "helsinki": Market("^OMXH25", ".HE", "EUR", 11.0),
    "us": Market("^GSPC", "", "USD", 9.5, first_year=2006, choose_until="2015-10-01", check_from="2016-01-01"),
}


# What held up best on Swedish purchases (docs/insider-research.md).
SWEDISH_BEST = ("Within 10% of the high", "Thinly traded (under 1 MSEK a day)", "Up over six months")


def market_of(entry: dict) -> str:
    if entry["source"] == "oslo":
        return "oslo"
    return "copenhagen" if "Copenhagen" in entry["market"] else "helsinki"


def read_notice(entry: dict, text: str) -> Notice:
    if entry["source"] == "nasdaq":
        text = nasdaq_body(text)
    return Notice(entry["company"], entry["published"][:10], entry["title"], text, "no" if looks_norwegian(text) else "en",
                  MARKETS[market_of(entry)].currency)


# A line of a PDF form's table with only a price and a number of shares.
PRICE_AND_VOLUME = re.compile(r"^(?:.*? {3,})?(?P<price>\d[\d.,]*)(?: ?DKK)? {3,}(?P<volume>\d[\d.,]*)$")


def form_text(page: str) -> str:
    """A PDF form's text, with each trade in its table written out as the web pages do."""
    lines = []
    for line in page.splitlines():
        if match := PRICE_AND_VOLUME.match(line.strip()):
            lines.append(f"DKK {match['price']} {match['volume']} shares")
        elif line.strip():
            lines.append(" ".join(line.split()))
    return "\n".join(lines)


def danish_forms() -> dict[int, list[str]]:
    """The attached forms per notice; most Danish companies publish the trade only there."""
    path = ROOT / "nordic" / "files_copenhagen.jsonl"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="\n") as lines:
        entries = [json.loads(line) for line in lines if line.endswith("\n")]
    return {entry["id"]: [form_text(text) for text in entry["texts"]] for entry in entries}


def write_purchases() -> None:
    texts, forms = load_texts(), danish_forms()
    rows = defaultdict(set)
    notices = defaultdict(int)
    for entry in load_lists():
        text = texts.get((entry["source"], entry["id"]))
        if text is None:
            continue
        market = market_of(entry)
        found = purchases_from_notice(read_notice(entry, text))
        if not found and market == "copenhagen":
            for form in forms.get(entry["id"], []):
                found += purchases_from_notice(replace(read_notice(entry, ""), text=form))
        notices[market] += 1
        symbol = f"{entry['symbol']}.OL" if market == "oslo" else ""
        for p in found:
            # A set: the same trade is often published in Norwegian and in English.
            rows[market].add((entry["company"], symbol, p.published, p.trade_date, p.person, p.role, p.related,
                              p.shares, round(p.price, 6), p.currency))
    for market, lines in rows.items():
        folder = ROOT / market
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "purchases.csv").open("w", encoding="utf-8", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(FIELDS)
            writer.writerows(sorted(lines, key=lambda row: (row[2], row[0], row[4])))
        print(f"{market}: {len(lines)} purchases in {notices[market]} notices, {len({row[0] for row in lines})} companies")


def us_role(relation: str, title: str) -> str:
    """The insider's position in the words the Swedish register's roles were given."""
    title = title.casefold()
    if re.search(r"chief financial|\bcfo\b|principal financial", title):
        return "CFO"
    if re.search(r"chief exec|\bceo\b|principal exec", title):
        return "CEO"
    if re.search(r"\bvice chair|deputy chair", title):
        return "Board member"
    if "chair" in title:
        return "Chair"
    return "Senior executive" if "Officer" in relation else "Board member"


def write_us_purchases(source: Path) -> None:
    """Directors' and officers' own decisions to buy; not large owners', nor plans set up beforehand."""
    folder = ROOT / "us"
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    with (folder / "purchases.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(FIELDS)
        for path in sorted(source.glob("*.csv")):
            grouped: dict[tuple, list[float]] = defaultdict(lambda: [0.0, 0.0])
            with path.open(encoding="utf-8", newline="") as rows:
                for r in csv.DictReader(rows):
                    symbol = r["symbol"].strip().upper().replace(".", "-")
                    ok = re.fullmatch(r"[A-Z]{1,5}(-[AB])?", symbol) and symbol not in ("NONE", "NA")
                    if not ok or not ("Director" in r["relation"] or "Officer" in r["relation"]) or r["plan"] in ("1", "true"):
                        continue
                    shares, price = float(r["shares"] or 0), float(r["price"] or 0)
                    if shares <= 0 or price <= 0:
                        continue
                    key = (r["issuer_cik"], symbol, r["filed"], r["trade_date"], r["person"],
                           us_role(r["relation"], r["title"]), r["direct"] == "I")
                    grouped[key][0] += shares
                    grouped[key][1] += shares * price
            for key, (shares, paid) in sorted(grouped.items(), key=lambda item: item[0][2]):
                writer.writerow([*key, shares, round(paid / shares, 6), "USD"])
                count += 1
    print(f"us: {count} purchases")


def load_purchases(market: str) -> list[dict]:
    with (ROOT / market / "purchases.csv").open(encoding="utf-8", newline="") as rows:
        return list(csv.DictReader(rows))


# Shares that Yahoo's search does not find by the name in the notices.
KNOWN_SYMBOLS = {
    "Wärtsilä": "WRT1V.HE", "Huhtamäki Oyj": "HUH1V.HE", "Ålandsbanken": "ALBBV.HE", "SRV Yhtiöt Oyj": "SRV1V.HE",
    "Oma Säästöpankki Oyj": "OMASP.HE", "A.P. Møller - Mærsk A/S": "MAERSK-B.CO", "Ørsted A/S": "ORSTED.CO",
    "Ringkjøbing Landbobank A/S": "RILBA.CO", "Flügger group A/S": "FLUG-B.CO", "Nilfisk Holding A/S": "NLFSK.CO",
}


def symbols(market: str) -> dict[str, str | None]:
    """Yahoo's symbol per company: the exchange's own code in Oslo, looked up by name elsewhere."""
    companies = {row["company"]: row["symbol"] for row in load_purchases(market)}
    if market in ("oslo", "us"):
        return companies
    path = ROOT / market / "symbols.json"
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    known.update({company: KNOWN_SYMBOLS[company] for company in companies if company in KNOWN_SYMBOLS})

    def look_up(company: str) -> tuple[str, str | None] | None:
        # Yahoo's search does not find "Wärtsilä" or a name that ends in "Oyj".
        plain = re.sub(r"[()]|\b(?:oyj|abp|a/s|plc|asa)\b", " ", unicodedata.normalize("NFKD", company), flags=re.IGNORECASE)
        query = " ".join(plain.encode("ascii", "ignore").decode().split())
        answer = swedish._yahoo_json("/v1/finance/search", {"q": query, "quotesCount": "8", "newsCount": "0"})
        if answer is None:
            return None
        wanted = issuer_key(company)
        for quote in answer.get("quotes", []):
            symbol = str(quote.get("symbol", ""))
            names = {issuer_key(quote.get("longname")), issuer_key(quote.get("shortname"))}
            if symbol.endswith(MARKETS[market].suffix) and (wanted in names or any(n and wanted and n.startswith(wanted.split()[0]) for n in names)):
                return company, symbol
        return company, None

    with ThreadPoolExecutor(3) as pool:
        known.update(found for found in pool.map(look_up, [c for c in companies if c not in known]) if found)
    path.write_text(json.dumps(known, indent=1, ensure_ascii=False), encoding="utf-8")
    return known


def fetch_prices(market: str) -> None:
    wanted = sorted({symbol for symbol in symbols(market).values() if symbol})
    random.Random(0).shuffle(wanted)  # so that a part of them is a fair sample
    swedish.CACHE = ROOT / market
    (ROOT / market / "prices").mkdir(parents=True, exist_ok=True)
    since = MARKETS[market].first_year - 1
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda symbol: swedish.fetch_prices(symbol, since), [MARKETS[market].index, *wanted]))
    print(f"{market}: {len(wanted)} shares, prices for {len(list((ROOT / market / 'prices').glob('*.csv'))) - 1}")


class MarketPrices(research.MatchedPrices):
    """Another market's prices, with turnover in SEK so that the same limits apply."""

    def __init__(self, market: str) -> None:
        super().__init__()
        self.turnover = self.turnover * MARKETS[market].sek
        # What one of today's shares was before later splits: the price insiders reported.
        paths = [ROOT / market / "prices" / f"{name}.csv" for name in self.names]
        splits = [pd.read_csv(p, index_col="day")["split"].reindex(self.days).fillna(1.0).to_numpy() for p in paths]
        after = np.cumprod(np.column_stack(splits)[::-1], axis=0)[::-1]
        self.as_reported = self.last * np.vstack([after[1:], np.ones(len(paths))])

    def reported_price(self, symbol: str, day: str) -> float:
        index = np.searchsorted(self.days, day, side="right") - 1
        return float(self.as_reported[index, self.column[symbol]]) if index >= 0 else math.nan


def use_market(market: str) -> None:
    """Point the Swedish scripts at this market's folder, index and periods."""
    swedish.CACHE = research.CACHE = ROOT / market
    swedish.MARKET = MARKETS[market].index
    research.CHOOSE_UNTIL, research.CHECK_FROM = MARKETS[market].choose_until, MARKETS[market].check_from


def build_features(market: str) -> None:
    prices = MarketPrices(market)
    found = symbols(market)
    own = defaultdict(list)
    off_price = 0
    for row in load_purchases(market):
        symbol = row["symbol"] if market == "us" else found.get(row["company"])
        if symbol not in prices.column:
            continue
        p = Purchase(
            person=row["person"], role=row["role"], issuer=row["company"], trade_date=row["trade_date"],
            published=row["published"], shares=float(row["shares"]), price=float(row["price"]),
            currency=row["currency"], related=row["related"] == "True",
        )
        traded_at = prices.reported_price(symbol, p.trade_date)
        p = settle_price(p, None if math.isnan(traded_at) else traded_at)
        # A price far from the market's is a misread, a grant, or another company that had the symbol before.
        if p.currency != MARKETS[market].currency or not 0.67 < p.price / traded_at < 1.5:
            off_price += 1
            continue
        own[symbol].append(p)
    lines = []
    for symbol, purchases in own.items():
        kept = [(p, False) for p in drop_joint_purchases(purchases)]
        lines += research.company_features(symbol, kept, [], prices, MARKETS[market].currency, MARKETS[market].first_year)
    events = pd.DataFrame(lines).sort_values(["day", "symbol"])
    events.to_csv(ROOT / market / "features.csv", index=False)
    print(f"{market}: {len(events)} company days, {events['symbol'].nunique()} companies; {off_price} purchases left out for their price")


def transfer(markets: list[str]) -> None:
    """The model and the rules that came out best in Sweden, on purchases they have never seen."""
    from research_models import FEATURES, Twins, swedish_model

    model, limit = swedish_model(pd.read_csv(ROOT / "features.csv"))
    groups = defaultdict(list)
    for market in markets:
        use_market(market)
        events = research.load_events()
        ranked = model.predict(events[FEATURES].astype(float))
        twins = Twins(events, MarketPrices(market))
        groups["Any purchase"].append(events)
        above = events[ranked >= limit]
        groups["Model: above the Swedish top-fifth level"].append(above)
        # Each market's own fifths, as its shares differ from Sweden's.
        top = events[ranked >= np.quantile(ranked, 0.8)]
        groups["Model: top fifth"].append(top)
        groups["Model: bottom fifth"].append(events[ranked <= np.quantile(ranked, 0.2)])
        for name in SWEDISH_BEST:
            groups[name].append(events[research.RULES[name](events).astype(bool)])
        cfo = events[events["cfo"]]
        groups["CFO bought"].append(cfo)
        against_twins = {"Any purchase": events, "Model: above the Swedish top-fifth level": above, "Model: top fifth": top, "CFO bought": cfo}
        for name, chosen in against_twins.items():
            groups[f"{name}, against twins"].append(twins.compare(chosen))
    print(f"\n## Swedish findings on {', '.join(markets)}, all years\n")
    joined = {name: pd.concat(parts, ignore_index=True) for name, parts in groups.items()}
    research.show({name: research.measure(events) for name, events in joined.items()})
    for name in ("Model: above the Swedish top-fifth level", "CFO bought"):
        print(f"\n## {name}, by year\n")
        research.show({year: research.measure(part) for year, part in joined[name].groupby(joined[name]["day"].str[:4])})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("purchases", "prices", "features", "results", "models", "transfer"))
    parser.add_argument("market", nargs="?", choices=[*MARKETS, "nordics"], help="nordics: only with transfer, the three together")
    parser.add_argument("--us", type=Path, help="purchases us: the folder us_register.py wrote")
    args = parser.parse_args()
    if args.step == "purchases":
        write_us_purchases(args.us) if args.market == "us" else write_purchases()
        return
    if args.step == "transfer" and args.market:
        transfer([m for m in MARKETS if m != "us"] if args.market == "nordics" else [args.market])
        return
    if args.market not in MARKETS:
        parser.error("name a market")
    use_market(args.market)
    if args.step == "prices":
        fetch_prices(args.market)
    elif args.step == "features":
        build_features(args.market)
    elif args.step == "results":
        research.choose()
        research.check()
    else:
        from research_models import models

        models(research.load_events(), MARKETS[args.market].check_from, MARKETS[args.market].choose_until)


if __name__ == "__main__":
    main()
