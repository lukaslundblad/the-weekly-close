"""Your own positions and how they did: a private page, never part of the web edition.

``holdings.txt`` (gitignored; ``WEEKLY_CLOSE_HOLDINGS_PATH`` to put it
elsewhere) holds one position per line: ticker, number of shares and the
average price paid, in the stock's currency. ``#`` starts a comment::

    # ticker     shares   average price
    BRAV.ST      120      84.50
    SWEC-B.ST    40       151.20

``python -m weekly_close.holdings [report.json]`` reads the newest report's
prices and writes ``holdings.html`` next to it, with each position's value,
gain since purchase, change this week and yearly dividend, and totals per
currency. The
report data and the web edition never contain holdings, so publishing the
site can't publish them; keep this page and the file on your own computer
(or a private target only).
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Sequence

import pandas as pd

from weekly_close.report.dividends import next_text, pays
from weekly_close.report.model import StockSnapshot, WeeklyReport
from weekly_close.report.splits import split_text
from weekly_close.report.spread import Spread, spread_from

log = logging.getLogger(__name__)

HOLDINGS_PATH_VARIABLE = "WEEKLY_CLOSE_HOLDINGS_PATH"
DEFAULT_HOLDINGS_PATH = Path("holdings.txt")
PAGE_NAME = "holdings.html"


@dataclass(frozen=True)
class Holding:
    ticker: str
    shares: float
    average_price: float


@dataclass
class Position:
    ticker: str
    shares: float
    average_price: float
    currency: str | None
    last: float | None  # None: no price in this report
    one_week: float | None = None
    name: str = ""  # the company's, or the ticker
    dividend_per_share: float | None = None  # the latest full year's; None: not known, 0: pays none
    next_dividend: str = ""  # "Thu 15 Apr", or the months it usually comes in

    @property
    def dividends(self) -> float | None:
        """What the position would pay in a year if the dividend stays the same."""
        return None if self.dividend_per_share is None else self.shares * self.dividend_per_share

    @property
    def cost(self) -> float:
        return self.shares * self.average_price

    @property
    def value(self) -> float | None:
        return None if self.last is None else self.shares * self.last

    @property
    def gain(self) -> float | None:
        return None if self.value is None else self.value - self.cost

    @property
    def gain_fraction(self) -> float | None:
        return None if self.gain is None or not self.cost else self.gain / self.cost

    @property
    def week_change_value(self) -> float | None:
        """How much the position's value moved this week, in its currency."""
        if self.value is None or self.one_week is None:
            return None
        return self.value - self.value / (1 + self.one_week)


@dataclass
class Totals:
    currency: str | None
    cost: float = 0.0
    value: float = 0.0
    week_change: float = 0.0
    dividends: float = 0.0

    @property
    def gain(self) -> float:
        return self.value - self.cost

    @property
    def gain_fraction(self) -> float | None:
        return self.gain / self.cost if self.cost else None


@dataclass
class Portfolio:
    positions: list[Position] = field(default_factory=list)
    totals: list[Totals] = field(default_factory=list)  # one per currency
    unpriced: list[str] = field(default_factory=list)  # tickers without a price in the report
    splits: list[str] = field(default_factory=list)  # recent share splits, as sentences
    spreads: list[Spread] = field(default_factory=list)  # one per currency with at least two positions


def holdings_path(env=None) -> Path:
    env = os.environ if env is None else env
    configured = (env.get(HOLDINGS_PATH_VARIABLE) or "").strip()
    return Path(configured) if configured else DEFAULT_HOLDINGS_PATH


def parse_holdings(text: str) -> tuple[list[Holding], list[str]]:
    """The positions, and a warning for each line that can't be read. A later line for the same ticker wins."""
    holdings: dict[str, Holding] = {}
    problems = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        try:
            if len(parts) != 3:
                raise ValueError
            ticker = parts[0].upper()
            shares, price = float(parts[1].replace(",", ".")), float(parts[2].replace(",", "."))
            if shares <= 0 or price <= 0:
                raise ValueError
        except ValueError:
            problems.append(f"line {number}: expected 'TICKER SHARES AVERAGE_PRICE', got {raw.strip()!r}")
            continue
        holdings[ticker] = Holding(ticker, shares, price)
    return list(holdings.values()), problems


def _dividend(stock: StockSnapshot | None) -> tuple[float | None, str]:
    """The latest full year's dividend per share without one-offs, and when the next one comes."""
    if stock is None or stock.dividends is None:
        return None, ""
    if not pays(stock.dividends):
        return 0.0, ""
    years = stock.dividends.years
    return (years[-1].amount if years else None), next_text(stock.dividends)


def portfolio(holdings: list[Holding], report: WeeklyReport) -> Portfolio:
    """Value each holding at the report's prices, with totals per currency."""
    prices = {row.ticker: row for row in report.overview}
    stocks = {stock.ticker: stock for stock in report.stocks}
    result = Portfolio()
    totals: dict[str | None, Totals] = {}
    for holding in holdings:
        row, stock = prices.get(holding.ticker), stocks.get(holding.ticker)
        last = row.last if row else (stock.last_close if stock else None)
        currency = row.currency if row else (stock.currency if stock else None)
        one_week = row.one_week if row else (stock.performance.one_week if stock else None)
        position = Position(holding.ticker, holding.shares, holding.average_price, currency, last, one_week)
        position.name = (stock.name if stock else None) or holding.ticker
        position.dividend_per_share, position.next_dividend = _dividend(stock)
        result.positions.append(position)
        if stock and stock.split:
            result.splits.append(f"{position.name}: {split_text(stock.split)}")
        if position.value is None:
            result.unpriced.append(holding.ticker)
            continue
        total = totals.setdefault(currency, Totals(currency))
        total.cost += position.cost
        total.value += position.value
        total.week_change += position.week_change_value or 0.0
        total.dividends += position.dividends or 0.0
    result.positions.sort(key=lambda p: p.value or 0.0, reverse=True)
    result.totals = list(totals.values())
    closes = {
        position.name: pd.Series(row.closes, index=row.dates, dtype=float)
        for position in result.positions if (row := prices.get(position.ticker)) and len(row.closes) == len(row.dates)
    }
    for currency in totals:
        values = {p.name: p.value for p in result.positions if p.currency == currency and p.value}
        if spread := spread_from(values, closes, currency):
            result.spreads.append(spread)
    return result


def render_page(report: WeeklyReport, book: Portfolio) -> str:
    from weekly_close.report.render import render_holdings

    return render_holdings(report, book)


def main(argv: Sequence[str] | None = None, env=None) -> int:
    from weekly_close.report.html import latest_report_data

    parser = argparse.ArgumentParser(
        prog="python -m weekly_close.holdings",
        description="Write a private page with your positions valued at a report's prices.",
    )
    parser.add_argument("report", nargs="?", type=Path, help="the report's .json (default: the newest)")
    parser.add_argument("--holdings", type=Path, help="the holdings file (default: holdings.txt)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    source = args.holdings or holdings_path(env)
    if not source.is_file():
        print(f"No holdings file at {source}. Create it: one 'TICKER SHARES AVERAGE_PRICE' per line.", file=sys.stderr)
        return 1
    holdings, problems = parse_holdings(source.read_text(encoding="utf-8"))
    for problem in problems:
        print(f"{source}: {problem}", file=sys.stderr)
    data_path = args.report or latest_report_data()
    if data_path is None or not Path(data_path).with_suffix(".json").is_file():
        print("No report data found. Generate a report first.", file=sys.stderr)
        return 1
    data_path = Path(data_path).with_suffix(".json")
    report = WeeklyReport.load(data_path)
    page = data_path.parent / PAGE_NAME
    page.write_text(render_page(report, portfolio(holdings, report)), encoding="utf-8")
    print(page.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
