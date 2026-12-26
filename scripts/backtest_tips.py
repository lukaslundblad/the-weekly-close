"""Backtest the weekly tips on Swedish shares (uses the downloads of the two scripts below).

    uv run python scripts/backtest_insiders.py fetch    # FI's insider register (slow the first time)
    uv run python scripts/backtest_scorecard.py fetch   # shares, prices, statements, short positions
    uv run python scripts/backtest_tips.py              # the tables, as Markdown

How it tests: at the last close of every week since August 2016, random
watchlists of ten larger shares get tips from the report's own code
(``report/tips.py``), from what was known that evening. The tips are scored
like the report scores them: the change from the next trading day's close to
the last close of the next week, against the average of the ten. Longer periods are there to see whether a tip
gets better with time.

Decided before the first run:
- Three rules are tried: the five scores; prices only (momentum, near the
  52-week high, calm); and everything (the scores, near the high, dividends).
- The rule is chosen on the weeks up to the end of 2021: the largest gap
  between buy and sell tips after one week. The weeks from 2022 judge it.
- It works if that gap from 2022 is positive with a t-value of 2 or more.

Changed after the first run: it counted from the evening's own close, and most
of the small gap came on the first day, before a reader could have bought. The
rule chosen is the same either way.

Not as clean as it looks: the "prices" and "everything" rules use measures
that did well in docs/scorecard-test.md, which covered the same years.
"""
import argparse
import math
import multiprocessing
import os
import warnings
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import numpy as np
import pandas as pd
from backtest_scorecard import LARGE_TURNOVER_SEK, YEAR, Shares, t_value

from weekly_close.report.tips import RULE, choose, part_ranks, points

RULES = {
    "scores": {"Value": True, "Quality": True, "Momentum": True, "Sentiment": True, "Risk": False},
    "prices": {"Momentum": True, "near_high": True, "Risk": False},
    "everything": RULE,
    "random": {},  # no rule: what the same number of tips does by chance
}

WEEKS = {"1 week": 1, "4 weeks": 4, "13 weeks": 13}
FLATTERED = "1 week, from the evening's own close"
LAST_CHOOSING_YEAR = "2021"
LISTS, SIZE = 60, 10
shares: Shares  # set once, inherited by the worker processes


def week_ends() -> list[int]:
    """The last trading day of every week."""
    last = {}
    for index, day in enumerate(shares.days):
        last[date.fromisoformat(day).isocalendar()[:2]] = index
    return [index for index in sorted(last.values()) if shares.days[index] >= "2016-08-01"]


def one_week(job: tuple[int, dict[str, int]]) -> list[dict]:
    position, ends = job
    stocks = {c: s for c, s in shares.snapshots(position).items() if shares.turnover[position, c] >= LARGE_TURNOVER_SEK}
    year, total = shares.close[position - YEAR + 1 : position + 1], shares.total
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        high = np.nanmax(year, axis=0)
        paid = total[position] / total[position - YEAR] / (shares.close[position] / shares.close[position - YEAR]) - 1
    for column, stock in stocks.items():
        stock.last_close, stock.metrics.fifty_two_week_high = float(shares.close[position, column]), float(high[column])
        stock.metrics.dividend_yield = None if math.isnan(paid[column]) else max(0.0, round(float(paid[column]), 4))
    # Bought at the first close after the tips are out; the last line shows what the evening's own close would add.
    later = {label: total[end] / total[position + 1] - 1 for label, end in ends.items() if end > position + 1}
    if "1 week" in ends:
        later[FLATTERED] = total[ends["1 week"]] / total[position] - 1
    columns = np.array(list(stocks))
    generator = np.random.default_rng(position)
    found: dict[tuple, list] = defaultdict(list)
    for _ in range(LISTS):
        picked = [int(c) for c in generator.choice(columns, SIZE, replace=False)]
        ticker_columns = {stocks[c].ticker: c for c in picked}
        for rule, parts in RULES.items():
            if parts:
                scored = points(part_ranks([stocks[c] for c in picked], parts), parts)
            else:
                scored = {stocks[c].ticker: float(place) for place, c in enumerate(picked)}
            buy, sell = choose(scored)
            if not buy:
                continue
            for label, change in later.items():
                average = np.mean(change[picked])
                bought = change[[ticker_columns[t] for t in buy]]
                sold = change[[ticker_columns[t] for t in sell]]
                found[rule, label].append((
                    bought.mean(), sold.mean(), average, (bought > average).mean(), (sold < average).mean(),
                    float(bought.mean() > average), float(sold.mean() < average),
                ))
    names = ("buy", "sell", "list", "buy_right", "sell_right", "buy_week", "sell_week")
    return [{"day": shares.days[position], "rule": rule, "period": label, **dict(zip(names, np.mean(rows, axis=0), strict=True))}
            for (rule, label), rows in found.items()]


def cell(series: pd.Series, weeks: int) -> str:
    return f"{series.mean() * 100:+.2f}% (t {t_value(series, weeks):.1f})"


def table(seen: pd.DataFrame, title: str) -> None:
    weeks_seen = seen["day"].nunique()
    print(f"\n**{title}** ({weeks_seen} weeks)\n")
    print("| Rule | Period | Buy tips against the list | Sell tips against the list | Buy minus sell | Buy tips right | Sell tips right |")
    print("|---|---|---|---|---|---|---|")
    for (rule, label), rows in seen.groupby(["rule", "period"], sort=False):
        overlap = WEEKS.get(label, 1)
        print(f"| {rule} | {label} | {cell(rows['buy'] - rows['list'], overlap)} | {cell(rows['sell'] - rows['list'], overlap)} "
              f"| {cell(rows['buy'] - rows['sell'], overlap)} | {rows['buy_right'].mean() * 100:.1f}% | {rows['sell_right'].mean() * 100:.1f}% |")


def main() -> None:
    global shares
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    shares = Shares()
    ends = week_ends()[:-1]  # the current week may not be over
    jobs = []
    for index, position in enumerate(ends[:-1]):
        later = {label: ends[index + weeks] for label, weeks in WEEKS.items() if index + weeks < len(ends)}
        jobs.append((position, later))
    with ProcessPoolExecutor(os.cpu_count(), multiprocessing.get_context("fork")) as pool:  # forked, so the tables are shared
        seen = pd.DataFrame([line for lines in pool.map(one_week, jobs, chunksize=8) for line in lines])
    early = seen["day"].str[:4] <= LAST_CHOOSING_YEAR
    table(seen[early], "Choosing the rule, 2016 to 2021")
    table(seen[~early], "Judging it, from 2022")
    table(seen, "All weeks")
    print("\n**Buy minus sell after one week, by year**\n")
    gaps = seen[seen["period"] == "1 week"].assign(gap=lambda d: d["buy"] - d["sell"], year=lambda d: d["day"].str[:4])
    print((gaps.pivot_table(index="year", columns="rule", values="gap") * 100).round(2).to_string())


if __name__ == "__main__":
    main()
