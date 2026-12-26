"""Backtest the scorecard's 1-5 scores on Swedish shares (live network).

    uv run python scripts/backtest_insiders.py fetch    # FI's insider register since July 2016 (about 45 minutes)
    uv run python scripts/backtest_scorecard.py fetch   # shares, prices and statements from Yahoo, short positions from FI
    uv run python scripts/backtest_scorecard.py run     # the result tables, as Markdown
    uv run python scripts/backtest_scorecard.py others  # the same for measures the scorecard doesn't use

Downloads are kept in output/backtest/, so a stopped run picks up where it was.

The question: does a stock with a 5 do better afterwards than one with a 1?
(For Risk: does a 5 go on swinging more, and is it paid for in return?)

How it tests: on the last trading day of every month, every share that trades
enough gets its scores from the report's own ``scorecards`` function, from
what was known that evening. The return counts from the next day's close, with
dividends, over 1, 3, 6 and 12 months.

- Prices, insider purchases and short positions: known the day they were published.
- Yearly statements: used from four months after the year ended, when a
  Swedish annual report has to be out. Yahoo has only the last four years, so
  Value and Quality can be judged on 2023 onwards only.

Decided before the first run: the measure is the return over three months of
the shares scored 5 minus those scored 1. A row works if the difference is
positive with a t-value of 2 or more over all months, and positive in both
halves of the period. The other horizons and groups are there to see whether
the answer is fragile, not to find a better one.

Added after the first run: how often scores that mean nothing do as well
(``luck``). It showed that a t-value of 2 is easier to reach here than planned.
"""
import argparse
import bisect
import json
import math
import time
import urllib.request
import warnings
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

from weekly_close import fi_registers as fi
from weekly_close.fundamentals import (
    CASH_ROWS,
    DEBT_ROWS,
    EBIT_ROWS,
    _latest,
    ev_to_ebit_from,
    gross_profit_to_assets_from,
    operating_margins_from,
    roic_from,
)
from weekly_close.report.model import InsiderBuying, Metrics, Performance, ShortInterest, StockSnapshot
from weekly_close.report.scorecard import ROW_NAMES, band, percentile_ranks, scorecards

CACHE = Path("output/backtest")
SHARES = CACHE / "scorecard"
MARKET = "^OMXSPI"
FIRST_PRICE_DAY = "2015-06-01"
SHORT_FILES = {
    "short_history.ods": "https://www.fi.se/sv/vara-register/blankningsregistret/GetHistFile/",
    "short_now.ods": "https://www.fi.se/sv/vara-register/blankningsregistret/GetAktuellFile/",
}


# --- Downloads ------------------------------------------------------------


def fetch_shares() -> dict[str, dict]:
    """Every share on Yahoo's Stockholm list (main market and First North), the most traded class per company."""
    path = SHARES / "shares.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    query = yf.EquityQuery("and", [yf.EquityQuery("eq", ["region", "se"]), yf.EquityQuery("is-in", ["exchange", "STO"])])
    found, offset, total = {}, 0, 1
    while offset < total:
        page = yf.screen(query, size=250, offset=offset, sortField="intradaymarketcap", sortAsc=False)
        total = page["total"]
        for quote in page["quotes"]:
            company = fi.issuer_key(quote.get("longName") or quote.get("shortName"))
            traded = (quote.get("averageDailyVolume3Month") or 0) * (quote.get("regularMarketPrice") or 0)
            if quote.get("quoteType") == "EQUITY" and company and traded > found.get(company, {}).get("traded", -1):
                found[company] = {"symbol": quote["symbol"], "traded": traded, "name": quote.get("longName"),
                                  "currency": quote.get("currency"), "statements": quote.get("financialCurrency")}
        offset += 250
        time.sleep(1)
    shares = {share.pop("symbol"): {**share, "company": company} for company, share in found.items()}
    path.write_text(json.dumps(shares, indent=1, ensure_ascii=False), encoding="utf-8")
    return shares


def fetch_share(symbol: str) -> None:
    """One share's daily prices and yearly statements."""
    handle = yf.Ticker(symbol)
    prices = SHARES / "prices" / f"{symbol}.csv"
    if not prices.exists():
        frame = handle.history(start=FIRST_PRICE_DAY, auto_adjust=False)
        if not frame.empty:
            frame.index = frame.index.strftime("%Y-%m-%d")
            frame[["Close", "Adj Close", "Volume"]].to_csv(prices, index_label="day")
    for name in ("income_stmt", "balance_sheet"):
        path = SHARES / name / f"{symbol}.csv"
        if symbol != MARKET and not path.exists():
            frame = getattr(handle, name)
            if frame is not None and not frame.empty:
                frame.columns = [column.date().isoformat() for column in frame.columns]
                frame.to_csv(path)


def fetch() -> None:
    for name in ("prices", "income_stmt", "balance_sheet"):
        (SHARES / name).mkdir(parents=True, exist_ok=True)
    for name, url in SHORT_FILES.items():
        if not (SHARES / name).exists():
            request = urllib.request.Request(url, headers={"User-Agent": fi.USER_AGENT, "Accept-Encoding": "*"})
            with urllib.request.urlopen(request, timeout=60) as answer:
                (SHARES / name).write_bytes(answer.read())

    def one(symbol: str) -> str | None:
        for attempt in range(3):
            try:
                fetch_share(symbol)
                return None
            except Exception as exc:
                error = f"{symbol}: {exc!r}"
                time.sleep(5 * (attempt + 1))
        return error

    symbols = [MARKET, *fetch_shares()]
    with ThreadPoolExecutor(4) as pool:
        failed = [error for error in pool.map(one, symbols) if error]
    counts = {name: len(list((SHARES / name).glob("*.csv"))) for name in ("prices", "income_stmt", "balance_sheet")}
    print(f"{len(symbols)} symbols, {counts}, {len(failed)} failed", *failed[:20], sep="\n")


# --- What was known on a day ----------------------------------------------

HORIZONS = {"1 month": 21, "3 months": 63, "6 months": 126, "12 months": 252}  # trading days
MAIN = "3 months"
MIN_TURNOVER_SEK = 1_000_000  # traded per day (median of 60); watchlist-sized shares are usually well above
LARGE_TURNOVER_SEK = 10_000_000
YEAR = 252
REPORT_MONTHS = 4  # from the year's end until its report counts as known
STALE_MONTHS = 18  # a year older than this is not used
SHORT_KNOWN_DAYS = 365


class Shares:
    """Prices as tables of trading days by shares, and what was known about each share when."""

    def __init__(self) -> None:
        self.about = fetch_shares()
        frames = {p.stem: pd.read_csv(p, index_col="day") for p in sorted((SHARES / "prices").glob("*.csv"))}
        self.days = list(frames.pop(MARKET).dropna(subset=["Close"]).index)
        self.names = [name for name in frames if name in self.about]

        def table(field: str) -> pd.DataFrame:
            return pd.DataFrame({n: frames[n][field].groupby(level=0).last().reindex(self.days) for n in self.names})

        close, volume = table("Close"), table("Volume")
        self.close = close.where(close > 0).ffill(limit=5).to_numpy()
        adjusted = table("Adj Close")
        # A share that stopped trading keeps its last price: the holder's money stays there.
        self.total = adjusted.where(adjusted > 0).ffill().to_numpy()
        self.turnover = (close * volume).fillna(0).rolling(60, min_periods=40).median().to_numpy()
        self.years = {n: self._years(n) for n in self.names}
        self.short = self._short_positions()
        self.insiders = self._insider_purchases()

    def _years(self, name: str) -> list[tuple[str, str, dict]]:
        """(known from, year end, figures) per yearly statement, newest first."""
        paths = [SHARES / kind / f"{name}.csv" for kind in ("income_stmt", "balance_sheet")]
        if not all(path.exists() for path in paths):
            return []
        income, balance = (pd.read_csv(path, index_col=0) for path in paths)
        years = []
        for end in sorted(set(income.columns) & set(balance.columns), reverse=True):
            one_income, one_balance = income[[end]], balance[[end]]
            margins = operating_margins_from(one_income)
            figures = {
                "ebit": _latest(one_income, EBIT_ROWS),
                "profit": _latest(one_income, ("Net Income Common Stockholders", "Net Income")),
                "shares": _latest(one_balance, ("Ordinary Shares Number", "Share Issued")),
                "debt": _latest(one_balance, DEBT_ROWS) or 0.0,
                "cash": _latest(one_balance, CASH_ROWS) or 0.0,
                "gross_profit_to_assets": gross_profit_to_assets_from(one_income, one_balance),
                "roic": roic_from(one_income, one_balance),
                "operating_margin": margins[0] if margins else None,
            }
            known = (pd.Timestamp(end) + pd.DateOffset(months=REPORT_MONTHS)).date().isoformat()
            years.append((known, end, figures))
        return years

    def _short_positions(self) -> dict[str, list[tuple[str, str, float]]]:
        """Per company: (position date, holder, share of the company), oldest first. Only 0.5% and up is public."""
        found = defaultdict(list)
        for name in SHORT_FILES:
            for row in fi.read_spreadsheet_rows((SHARES / name).read_bytes()):
                if len(row) < 5 or not row[4][:4].isdigit():
                    continue
                text = row[3].replace(",", ".")
                share = 0.0 if text.startswith("<") else float(text) / 100
                found[fi.issuer_key(row[1])].append((row[4][:10], row[0].casefold(), share))
        return {company: sorted(rows) for company, rows in found.items()}

    def _insider_purchases(self) -> dict[str, list[tuple[str, str]]]:
        """Per company: (published, person), oldest first; counted as in the report."""
        from backtest_insiders import load_rows

        purchases = [p for p in map(fi.purchase_from_row, load_rows()) if p is not None]
        found = defaultdict(list)
        for p in fi.drop_joint_purchases(purchases):
            found[fi.issuer_key(p.issuer)].append((p.published, fi.person_key(p.person)))
        return {company: sorted(rows) for company, rows in found.items()}

    def short_interest(self, company: str, day: str) -> ShortInterest | None:
        """The public short positions the evening of ``day`` (a position is published the day after)."""
        rows = self.short.get(company, [])

        def total(before: str) -> float:
            holders = {holder: share for when, holder, share in rows if when < before}
            return sum(holders.values())

        day_before = (date.fromisoformat(day) - timedelta(days=SHORT_KNOWN_DAYS)).isoformat()
        week_before = (date.fromisoformat(day) - timedelta(days=7)).isoformat()
        now = total(day)
        if not now and not any(day_before <= when < day for when, _, _ in rows):
            return None
        return ShortInterest(percent=now or None, as_of=day, change=now - total(week_before))

    def insider_buying(self, company: str, day: str) -> InsiderBuying | None:
        since = (date.fromisoformat(day) - timedelta(days=fi.INSIDER_WINDOW_DAYS - 1)).isoformat()
        people = {person for published, person in self.insiders.get(company, []) if since <= published <= day}
        return InsiderBuying(people=len(people)) if people else None

    def value_and_quality(self, name: str, position: int, column: int) -> dict[str, float | None]:
        """The scorecard's figures from the newest yearly statement that was out."""
        day = self.days[position]
        stale = (pd.Timestamp(day) - pd.DateOffset(months=STALE_MONTHS)).date().isoformat()
        figures = next((f for known, end, f in self.years[name] if known <= day and end > stale), None)
        if figures is None:
            return {}
        result = {key: figures[key] for key in ("gross_profit_to_assets", "roic", "operating_margin")}
        about = self.about[name]
        if about["statements"] and about["currency"] == about["statements"] and figures["shares"]:
            # Yahoo adjusts both its prices and its share counts for later splits, so they go together.
            market_value = self.close[position, column] * figures["shares"]
            if figures["profit"] and figures["profit"] > 0:
                result["pe_ratio"] = market_value / figures["profit"]
            result["ev_to_ebit"] = ev_to_ebit_from(market_value + figures["debt"] - figures["cash"], figures["ebit"])
        return result

    def month_ends(self) -> list[int]:
        last = {day[:7]: i for i, day in enumerate(self.days)}
        first = bisect.bisect_left(self.days, "2016-08-01")  # the insider register starts in July 2016
        return [i for i in sorted(last.values()) if i >= first and i + 1 < len(self.days)][:-1]

    def snapshots(self, position: int) -> dict[int, StockSnapshot]:
        """Every share that trades enough as the report would have seen it, by column."""
        day = self.days[position]
        window = self.close[position - 126 : position + 1]
        usable = (
            (self.turnover[position] >= MIN_TURNOVER_SEK)
            & ~np.isnan(self.close[position])
            & ((~np.isnan(window)).sum(axis=0) >= 120)
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # columns without prices
            volatility = np.nanstd(window[1:] / window[:-1] - 1, axis=0, ddof=1) * math.sqrt(YEAR)
            drawdown = np.nanmin(window / np.fmax.accumulate(window, axis=0) - 1, axis=0)

        def at(months: int) -> np.ndarray:
            when = (pd.Timestamp(day) - pd.DateOffset(months=months)).date().isoformat()
            index = bisect.bisect_right(self.days, when) - 1
            return self.close[index] if index >= 0 else np.full(len(self.names), np.nan)

        momentum, half_year = at(1) / at(12) - 1, window[-1] / window[0] - 1
        found = {}
        for column in np.flatnonzero(usable):
            name = self.names[column]
            company = self.about[name]["company"]
            found[int(column)] = StockSnapshot(
                ticker=name,
                metrics=Metrics(
                    volatility=float(volatility[column]), max_drawdown=float(drawdown[column]),
                    momentum_12_1=float(momentum[column]), **self.value_and_quality(name, position, column),
                ),
                performance=Performance(six_months=float(half_year[column])),
                insider_buying=self.insider_buying(company, day),
                short_interest=self.short_interest(company, day),
            )
        return found

    def later_return(self, position: int, horizon: int) -> np.ndarray | None:
        """Return with dividends from the next day's close, less that of shares traded about as much."""
        start, end = position + 1, position + 1 + horizon
        if end >= len(self.days):
            return None
        return self.total[end] / self.total[start] - 1

    def later_volatility(self, position: int, horizon: int) -> np.ndarray | None:
        start, end = position + 1, position + 1 + horizon
        if end >= len(self.days):
            return None
        window = self.close[start : end + 1]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanstd(window[1:] / window[:-1] - 1, axis=0, ddof=1) * math.sqrt(YEAR)


# --- The test -------------------------------------------------------------


def against_peers(returns: np.ndarray, turnover: np.ndarray, columns: np.ndarray) -> np.ndarray:
    """Returns less the average of the same third by turnover; the most extreme 1% each way is pulled in."""
    values = np.full(len(returns), np.nan)
    known = columns[~np.isnan(returns[columns])]
    clipped = np.clip(returns[known], *np.quantile(returns[known], [0.01, 0.99]))
    thirds = np.searchsorted(np.quantile(turnover[known], [1 / 3, 2 / 3]), turnover[known])
    for third in range(3):
        values[known[thirds == third]] = clipped[thirds == third] - clipped[thirds == third].mean()
    return values


def observations(shares: Shares) -> pd.DataFrame:
    """One line per month, share and row: the score and what followed."""
    lines = []
    for position in shares.month_ends():
        stocks = shares.snapshots(position)
        cards = scorecards(list(stocks.values()))
        columns = np.array(list(stocks))
        later = {}
        for label, horizon in HORIZONS.items():
            returns = shares.later_return(position, horizon)
            later[label] = None if returns is None else against_peers(returns, shares.turnover[position], columns)
        swings = shares.later_volatility(position, HORIZONS[MAIN])
        for column, stock in stocks.items():
            scores = {score.name: score.value for score in cards[stock.ticker]}
            line = {"month": shares.days[position][:7], "symbol": stock.ticker,
                    "turnover": shares.turnover[position, column],
                    "volatility": None if swings is None else swings[column], **scores}
            for label, values in later.items():
                line[label] = None if values is None else values[column]
            lines.append(line)
    return pd.DataFrame(lines)


def t_value(series: pd.Series, months: int) -> float:
    """Mean over its standard error for monthly figures whose return periods overlap (Newey-West)."""
    values = series.to_numpy(float)
    rest = values - values.mean()
    variance = (rest**2).sum() + 2 * sum(
        (1 - lag / (months + 1)) * (rest[lag:] * rest[:-lag]).sum() for lag in range(1, months + 1) if lag < len(rest)
    )
    return float(values.mean() / (math.sqrt(variance) / len(values))) if variance > 0 else math.nan


def spread(seen: pd.DataFrame, row: str, label: str) -> pd.Series:
    """Per month: the average return of the 5s minus that of the 1s."""
    means = seen.dropna(subset=[row, label]).groupby(["month", row])[label].mean().unstack()
    if not {1, 5} <= set(means.columns):
        return pd.Series(dtype=float)
    return (means[5] - means[1]).dropna()


def cell(series: pd.Series, label: str) -> str:
    if len(series) < 12:
        return "too few"
    return f"{series.mean() * 100:+.1f}% (t {t_value(series, HORIZONS[label] // 21):.1f})"


def luck(seen: pd.DataFrame, row: str, tries: int = 400) -> float:
    """How often scores that mean nothing give a t-value as far from zero as the real ones.

    Each share gets another share's whole history of scores, so they stay as
    many and change as slowly. Overlapping returns over few months make large
    t-values more common than the usual tables say.
    """
    known = seen.dropna(subset=[MAIN])
    scores = known.pivot(index="month", columns="symbol", values=row).to_numpy()
    returns = known.pivot(index="month", columns="symbol", values=MAIN)
    months, returns = returns.index, returns.to_numpy()
    there, filled = ~np.isnan(returns), np.nan_to_num(returns)
    generator = np.random.default_rng(3)
    real, as_large = abs(t_value(spread(seen, row, MAIN), HORIZONS[MAIN] // 21)), 0
    for _ in range(tries):
        shuffled = scores[:, generator.permutation(scores.shape[1])]
        means = []
        for score in (5, 1):
            held = (shuffled == score) & there
            count = held.sum(axis=1)
            means.append(np.where(count, (filled * held).sum(axis=1) / np.maximum(count, 1), np.nan))
        gap = pd.Series(means[0] - means[1], index=months).dropna()
        as_large += abs(t_value(gap, HORIZONS[MAIN] // 21)) >= real
    return as_large / tries


def print_tables(seen: pd.DataFrame) -> None:
    print(f"{seen['month'].min()} to {seen['month'].max()}, {seen['symbol'].nunique()} shares, "
          f"{seen.groupby('month').size().median():.0f} in a typical month\n")
    print(f"**Return after {MAIN} by score, against shares traded about as much**\n")
    print("| Row | Months | 1 | 2 | 3 | 4 | 5 | 5 minus 1 | First half | Second half | Meaningless scores do as well |")
    print("|---|---|" + "---|" * 9)
    for row in ROW_NAMES:
        known = seen.dropna(subset=[row, MAIN])
        means = known.groupby(["month", row])[MAIN].mean().unstack().mean()
        gap = spread(seen, row, MAIN)
        half = len(gap) // 2
        print(f"| {row} | {len(gap)} | " + " | ".join(f"{means.get(s, math.nan) * 100:+.1f}%" for s in range(1, 6))
              + f" | {cell(gap, MAIN)} | {cell(gap[:half], MAIN)} | {cell(gap[half:], MAIN)} | {luck(seen, row) * 100:.0f}% |")
    print("\n**5 minus 1 over other periods, and among larger shares**\n")
    print("| Row | " + " | ".join(HORIZONS) + f" | {MAIN}, 10 MSEK a day or more |")
    print("|---|" + "---|" * (len(HORIZONS) + 1))
    large = seen[seen["turnover"] >= LARGE_TURNOVER_SEK]
    for row in ROW_NAMES:
        cells = [cell(spread(seen, row, label), label) for label in HORIZONS]
        print(f"| {row} | " + " | ".join(cells) + f" | {cell(spread(large, row, MAIN), MAIN)} |")
    print(f"\n**How much shares swing in the following {MAIN} (yearly rate), by Risk score**\n")
    swings = seen.dropna(subset=["Risk", "volatility"]).groupby("Risk")["volatility"].median()
    print("| 1 | 2 | 3 | 4 | 5 |\n|---|---|---|---|---|")
    print("| " + " | ".join(f"{swings[s] * 100:.0f}%" for s in range(1, 6)) + " |")


def print_watchlists(shares: Shares, size: int = 10, lists: int = 100) -> None:
    """The scores as the report gives them: ranked within a random watchlist of larger shares."""
    generator = np.random.default_rng(1)
    gaps, wins = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    for position in shares.month_ends():
        returns = shares.later_return(position, HORIZONS[MAIN])
        if returns is None:
            continue
        stocks = {c: s for c, s in shares.snapshots(position).items()
                  if shares.turnover[position, c] >= LARGE_TURNOVER_SEK and not np.isnan(returns[c])}
        columns = np.array(list(stocks))
        returns = np.clip(returns, *np.quantile(returns[columns], [0.01, 0.99]))
        for _ in range(lists):
            picked = generator.choice(columns, size, replace=False)
            cards = scorecards([stocks[c] for c in picked])
            for row in range(len(ROW_NAMES)):
                scores = {c: cards[stocks[c].ticker][row].value for c in picked}
                top = [returns[c] for c in picked if scores[c] == 5]
                bottom = [returns[c] for c in picked if scores[c] == 1]
                if top and bottom:
                    gaps[ROW_NAMES[row]][shares.days[position][:7]].append(np.mean(top) - np.mean(bottom))
                    wins[ROW_NAMES[row]].append(np.mean(top) > np.mean(bottom))
    print(f"\n**Random watchlists of {size}, {lists} a month, shares traded for 10 MSEK a day or more**\n")
    print(f"| Row | 5 minus 1 after {MAIN} | The 5s did better than the 1s in |")
    print("|---|---|---|")
    for row in ROW_NAMES:
        monthly = pd.Series({month: np.mean(values) for month, values in gaps[row].items()}).sort_index()
        print(f"| {row} | {cell(monthly, MAIN)} | {np.mean(wins[row]) * 100:.0f}% of the lists |")


# --- Other measures -------------------------------------------------------


def _ranked(values: np.ndarray) -> np.ndarray:
    return pd.Series(values).rank(pct=True).to_numpy()


def other_measures(shares: Shares, position: int, columns: np.ndarray) -> dict[str, np.ndarray]:
    """Measures the scorecard doesn't use, chosen before any was tested; higher is meant to be better."""
    close, total = shares.close[: position + 1, columns], shares.total[: position + 1, columns]
    year = close[-YEAR:]
    momentum, swings = close[-21] / year[0] - 1, np.nanstd(year[1:] / year[:-1] - 1, axis=0, ddof=1)
    half_year, near_high = close[-1] / close[-127] - 1, close[-1] / np.nanmax(year, axis=0)
    calm = _ranked(-swings)
    measures = {
        "Momentum as today (12-1 and 6 months)": _ranked(momentum) + _ranked(half_year),
        "Near its 52-week high": near_high,
        "Above its 200-day average": close[-1] / np.nanmean(close[-200:], axis=0),
        "Momentum over swings": momentum / swings,
        "Calm: small swings in 12 months": -swings,
        "Momentum and calm": _ranked(momentum) + calm,
        "Fell in the last month": -close[-1] / close[-21],
        "Dividend yield": (total[-1] / total[-YEAR]) / (close[-1] / close[-YEAR]) - 1,
        "Momentum row with the 52-week high added": _ranked(momentum) + _ranked(half_year) + _ranked(near_high),
    }
    enough = (~np.isnan(year)).sum(axis=0) >= YEAR - 12
    return {name: np.where(enough, values, np.nan) for name, values in measures.items()}


def print_others(shares: Shares, size: int = 10, lists: int = 60) -> None:
    generator = np.random.default_rng(1)
    months, gaps = [], defaultdict(lambda: defaultdict(list))
    for position in shares.month_ends():
        returns = shares.later_return(position, HORIZONS[MAIN])
        if returns is None:
            continue
        month, turnover = shares.days[position][:7], shares.turnover[position]
        columns = np.flatnonzero((turnover >= MIN_TURNOVER_SEK) & ~np.isnan(shares.close[position]) & ~np.isnan(returns))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            measures = other_measures(shares, position, columns)
        months.append(pd.DataFrame({
            "month": month, "symbol": columns, "turnover": turnover[columns],
            MAIN: against_peers(returns, turnover, columns)[columns],
            **{name: np.ceil(_ranked(values) * 5) for name, values in measures.items()},
        }))
        large = np.flatnonzero(turnover[columns] >= LARGE_TURNOVER_SEK)
        clipped = np.clip(returns[columns], *np.quantile(returns[columns[large]], [0.01, 0.99]))
        for _ in range(lists):
            picked = generator.choice(large, size, replace=False)
            for name, values in measures.items():
                ranks = percentile_ranks({i: values[i] for i in picked if not np.isnan(values[i])})
                top = [clipped[i] for i, rank in ranks.items() if band(rank) == 5]
                bottom = [clipped[i] for i, rank in ranks.items() if band(rank) == 1]
                if top and bottom:
                    gaps[name][month].append(np.mean(top) - np.mean(bottom))
    seen = pd.concat(months)
    print("| Measure | 5 minus 1 | First half | Second half | 10 MSEK a day or more | Meaningless scores do as well "
          "| Lists of 10: 5 minus 1 | The 5s did better in |")
    print("|---|" + "---|" * 7)
    for name, by_month in gaps.items():
        gap, large = spread(seen, name, MAIN), spread(seen[seen["turnover"] >= LARGE_TURNOVER_SEK], name, MAIN)
        half = len(gap) // 2
        in_lists = pd.Series({month: np.mean(values) for month, values in by_month.items()})
        wins = np.mean([value > 0 for values in by_month.values() for value in values])
        print(f"| {name} | {cell(gap, MAIN)} | {cell(gap[:half], MAIN)} | {cell(gap[half:], MAIN)} | {cell(large, MAIN)} "
              f"| {luck(seen, name) * 100:.0f}% | {cell(in_lists, MAIN)} | {wins * 100:.0f}% |")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("fetch", "run", "others"), help="others: measures the scorecard doesn't use")
    step = parser.parse_args().step
    if step == "fetch":
        fetch()
        return
    shares = Shares()
    if step == "others":
        print_others(shares)
        return
    seen = observations(shares)
    seen.to_csv(SHARES / "observations.csv", index=False)
    print_tables(seen)
    print_watchlists(shares)


if __name__ == "__main__":
    main()
