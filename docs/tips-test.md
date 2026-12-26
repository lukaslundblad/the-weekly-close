# Do the weekly tips work?

Every edition gives buy and sell tips on the watchlist, by one fixed rule (`src/weekly_close/report/tips.py`), and scores the tips of the edition before. This is a test of the rule on Swedish shares, every week from August 2016 to December 2026.

## In short

- **After one week the tips are no better than chance.** The buy tips beat their list 50% of the time and the sell tips fell behind it 52%; stocks picked at random managed 50% and 51%.
- **After three months there is a small pattern**, mostly in the sell tips: they did 1.6 percentage points worse than their list. Nearly all of it comes from 2022 onwards.
- The rule **did not pass** the test set up beforehand (a gap between buy and sell tips after one week, from 2022, with a t-value of at least 2; it was 0.3).

So the running score on the tips page is an honest record to learn from, not a reason to trade. Expect it to hover around half right.

## The rule

A stock's points are its average place in the list on seven things that count the same: the scores for Value, Quality, Momentum and Sentiment, a low Risk score, how near the price is to its 52-week high, and the dividend yield. One in five of the list with the most points gets a buy tip, one in five with the fewest a sell tip, three each way at most. A list needs four stocks.

Three rules were tried: *everything* (the one above), *scores* (the five scores only) and *prices* (momentum, near the high, calm). It was decided beforehand to pick the one with the largest gap between buy and sell tips after one week up to the end of 2021, and to judge it on the weeks from 2022.

## The result

"Against the list" is compared with the average of the ten shares in the same list. *Random* gives the same number of tips with no rule.

**Choosing the rule, 2016 to 2021** (283 weeks)

| Rule | Period | Buy tips against the list | Sell tips against the list | Buy minus sell | Buy tips right | Sell tips right |
|---|---|---|---|---|---|---|
| prices | 1 week | -0.02% (t -0.4) | -0.06% (t -0.7) | +0.04% (t 0.3) | 49.9% | 52.5% |
| prices | 4 weeks | -0.18% (t -1.0) | -0.24% (t -0.9) | +0.06% (t 0.1) | 48.8% | 53.8% |
| prices | 13 weeks | -0.34% (t -0.7) | -0.92% (t -1.1) | +0.59% (t 0.5) | 47.8% | 54.8% |
| prices | 1 week, from the evening's own close | +0.01% (t 0.1) | -0.10% (t -1.0) | +0.11% (t 0.6) | 49.7% | 53.4% |
| everything | 1 week | -0.00% (t -0.0) | -0.09% (t -1.0) | +0.09% (t 0.7) | 50.1% | 52.6% |
| everything | 4 weeks | -0.14% (t -0.8) | -0.26% (t -0.9) | +0.12% (t 0.3) | 49.0% | 53.9% |
| everything | 13 weeks | -0.40% (t -0.7) | -1.03% (t -1.3) | +0.63% (t 0.5) | 48.2% | 54.8% |
| everything | 1 week, from the evening's own close | +0.02% (t 0.4) | -0.12% (t -1.2) | +0.14% (t 0.9) | 50.1% | 53.4% |
| random | 1 week | -0.01% (t -0.6) | -0.02% (t -0.9) | +0.01% (t 0.3) | 49.2% | 51.5% |
| random | 4 weeks | +0.05% (t 1.0) | +0.03% (t 0.5) | +0.02% (t 0.3) | 48.5% | 51.6% |
| random | 13 weeks | +0.08% (t 1.0) | -0.02% (t -0.3) | +0.10% (t 0.8) | 47.8% | 52.8% |
| random | 1 week, from the evening's own close | -0.02% (t -0.7) | -0.03% (t -1.0) | +0.01% (t 0.3) | 48.8% | 51.6% |
| scores | 1 week | +0.01% (t 0.2) | -0.02% (t -0.2) | +0.03% (t 0.2) | 50.2% | 52.0% |
| scores | 4 weeks | -0.10% (t -0.5) | -0.00% (t -0.0) | -0.09% (t -0.2) | 48.7% | 52.5% |
| scores | 13 weeks | -0.63% (t -1.5) | -0.57% (t -0.5) | -0.06% (t -0.0) | 47.0% | 54.0% |
| scores | 1 week, from the evening's own close | +0.03% (t 0.4) | +0.00% (t 0.0) | +0.02% (t 0.1) | 50.2% | 52.5% |

**Judging it, from 2022** (258 weeks)

| Rule | Period | Buy tips against the list | Sell tips against the list | Buy minus sell | Buy tips right | Sell tips right |
|---|---|---|---|---|---|---|
| scores | 1 week | +0.00% (t 0.0) | -0.03% (t -0.3) | +0.03% (t 0.2) | 50.5% | 51.5% |
| scores | 4 weeks | +0.27% (t 1.2) | -0.61% (t -1.4) | +0.88% (t 1.5) | 51.4% | 53.9% |
| scores | 13 weeks | +1.35% (t 2.9) | -1.71% (t -1.4) | +3.06% (t 2.0) | 53.6% | 57.2% |
| scores | 1 week, from the evening's own close | +0.07% (t 0.9) | -0.14% (t -1.2) | +0.21% (t 1.2) | 51.4% | 52.6% |
| prices | 1 week | +0.01% (t 0.1) | -0.02% (t -0.2) | +0.03% (t 0.2) | 50.3% | 51.5% |
| prices | 4 weeks | +0.29% (t 1.1) | -0.55% (t -1.6) | +0.84% (t 1.4) | 51.8% | 53.4% |
| prices | 13 weeks | +1.31% (t 2.2) | -1.39% (t -1.5) | +2.70% (t 1.8) | 53.5% | 55.5% |
| prices | 1 week, from the evening's own close | +0.07% (t 0.8) | -0.12% (t -1.1) | +0.19% (t 1.0) | 51.0% | 52.3% |
| everything | 1 week | +0.02% (t 0.3) | -0.03% (t -0.3) | +0.05% (t 0.3) | 50.7% | 51.5% |
| everything | 4 weeks | +0.42% (t 1.7) | -0.78% (t -2.3) | +1.19% (t 2.2) | 52.5% | 54.4% |
| everything | 13 weeks | +1.77% (t 3.1) | -2.30% (t -2.7) | +4.08% (t 3.2) | 55.3% | 57.6% |
| everything | 1 week, from the evening's own close | +0.11% (t 1.4) | -0.16% (t -1.6) | +0.27% (t 1.6) | 51.8% | 52.3% |
| random | 1 week | +0.01% (t 0.6) | +0.02% (t 0.7) | -0.00% (t -0.1) | 49.8% | 50.8% |
| random | 4 weeks | +0.02% (t 0.3) | -0.01% (t -0.1) | +0.02% (t 0.3) | 49.9% | 50.3% |
| random | 13 weeks | +0.13% (t 1.7) | +0.06% (t 0.7) | +0.06% (t 0.5) | 50.0% | 50.4% |
| random | 1 week, from the evening's own close | +0.01% (t 0.3) | +0.03% (t 1.0) | -0.02% (t -0.5) | 49.7% | 50.8% |

**All weeks** (541 weeks)

| Rule | Period | Buy tips against the list | Sell tips against the list | Buy minus sell | Buy tips right | Sell tips right |
|---|---|---|---|---|---|---|
| prices | 1 week | -0.01% (t -0.2) | -0.04% (t -0.6) | +0.03% (t 0.3) | 50.1% | 52.0% |
| prices | 4 weeks | +0.04% (t 0.3) | -0.39% (t -1.8) | +0.43% (t 1.2) | 50.2% | 53.7% |
| prices | 13 weeks | +0.43% (t 1.1) | -1.14% (t -1.8) | +1.57% (t 1.6) | 50.4% | 55.1% |
| prices | 1 week, from the evening's own close | +0.04% (t 0.7) | -0.11% (t -1.5) | +0.15% (t 1.2) | 50.3% | 52.9% |
| everything | 1 week | +0.01% (t 0.3) | -0.06% (t -1.0) | +0.07% (t 0.7) | 50.4% | 52.0% |
| everything | 4 weeks | +0.13% (t 0.8) | -0.50% (t -2.3) | +0.63% (t 1.8) | 50.7% | 54.1% |
| everything | 13 weeks | +0.61% (t 1.4) | -1.62% (t -2.7) | +2.23% (t 2.3) | 51.5% | 56.1% |
| everything | 1 week, from the evening's own close | +0.07% (t 1.3) | -0.14% (t -2.0) | +0.20% (t 1.8) | 50.9% | 52.9% |
| random | 1 week | +0.00% (t 0.1) | -0.00% (t -0.1) | +0.00% (t 0.1) | 49.5% | 51.2% |
| random | 4 weeks | +0.03% (t 0.9) | +0.01% (t 0.3) | +0.02% (t 0.4) | 49.2% | 51.0% |
| random | 13 weeks | +0.10% (t 1.8) | +0.02% (t 0.3) | +0.09% (t 0.9) | 48.8% | 51.7% |
| random | 1 week, from the evening's own close | -0.01% (t -0.3) | -0.00% (t -0.0) | -0.01% (t -0.2) | 49.2% | 51.2% |
| scores | 1 week | +0.01% (t 0.1) | -0.02% (t -0.3) | +0.03% (t 0.3) | 50.4% | 51.8% |
| scores | 4 weeks | +0.08% (t 0.5) | -0.29% (t -1.1) | +0.37% (t 1.0) | 50.0% | 53.2% |
| scores | 13 weeks | +0.29% (t 0.8) | -1.10% (t -1.3) | +1.39% (t 1.3) | 50.1% | 55.5% |
| scores | 1 week, from the evening's own close | +0.05% (t 0.9) | -0.07% (t -0.7) | +0.11% (t 0.9) | 50.8% | 52.6% |

**Buy minus sell after one week, by year**

```text
rule  everything  prices  random  scores
year                                    
2016       -0.06   -0.01    0.06    0.11
2017        0.47    0.43    0.10    0.26
2018        0.15    0.20   -0.01    0.11
2019       -0.10   -0.20    0.00   -0.13
2020       -0.62   -0.77   -0.04   -0.56
2021        0.60    0.55   -0.03    0.43
2022        0.12    0.06   -0.14   -0.29
2023        0.20    0.11    0.12    0.31
2024        0.03    0.00   -0.06    0.03
2025        0.06    0.14    0.03    0.13
2026       -0.15   -0.19    0.02   -0.03
```

**How to read it**

- **The gap depends on when you buy.** Counted from the Friday close the tips are worked out at, it is three times as large (+0.20% against +0.07%). Nobody can buy at that price once the edition is out, so the report counts from the next close. The first run of this test counted from Friday; it was changed when this showed. The rule chosen is the same either way.
- **The longer periods overlap**, so neighbouring weeks share most of their return and a t-value of 2 is easier to reach than it looks (see [the scorecard's test](scorecard-test.md)).
- **"Near the high" and dividends** were already known to have done well in these years when the rules were written. That flatters *everything* and *prices*.

## How it was done

At the last close of every week, 60 random lists of ten shares that trade for at least 10 MSEK a day got tips from the report's own code, using only what was known that evening. Shares, accounts, insider purchases, short positions and their limits are the same as in [the scorecard's test](scorecard-test.md): companies that have left the market are missing, yearly accounts start in 2023, and trading costs are not taken off.

```powershell
uv run python scripts/backtest_insiders.py fetch    # the insider register, slow the first time
uv run python scripts/backtest_scorecard.py fetch   # shares, prices, accounts and short positions
uv run python scripts/backtest_tips.py              # the tables, in about half a minute
```
