# Looking for the insider purchases that matter

The score in [insider-signals.md](insider-signals.md) did not work, so 45 other rules and two models were tested on the same ten years of Swedish insider purchases, and then on Norway, Denmark, Finland and the US. This is what was tried and what was left.

## In short

- **No simple rule is good enough to call a purchase strong.** Several insiders at once, the CEO, the CFO, large amounts, buying after a fall and the first purchase in a year did not reliably beat similar shares in 2016-2021.
- **One model passed every test, narrowly.** Its top fifth beat similar shares by 2.7% over 60 trading days in 2022-2026. Against the shares most like them, and after costs, about 0.5% is left, and the advantage has shrunk since 2024.
- **The model also works on purchases it had never seen.** Trained on Sweden only, its picks beat similar shares in the US (+3.6% over 60 trading days, 2006-2026) and in Norway, Denmark and Finland together (+2.3%, 2016-2026). In the US something is left after costs; in the Nordic countries it is not.
- **A CFO buying is a strong sign in the US, and only there:** +3.2% over 60 trading days, positive in 20 of 21 years. In the Nordic countries it says nothing reliable.
- **So the report still shows facts and no label.** What was found is real but, in the markets the watchlist is about, no bigger than the cost of trading on it.

## How it was judged

The way to judge was fixed before the first run, because the best of 45 rules always looks good:

1. Rules are compared on 2016-2021 only. The measure is the return over 60 trading days from the next day's open, minus shares in the same third by turnover and the same third by price change over six months.
2. A rule with a t-value of 2 or more goes on to a check on 2022-2026. About one useless rule in forty gets that far by luck.
3. It holds up if the check gives a t-value of 2 or more again, a gain after trading costs (a rough 0.5% to 3% there and back, by turnover), and more than purchases in general.

## Rules that went on to the check

| Rule | 2016-2021 | 2022-2026 | 2022-2026 after costs |
|------|-----------|-----------|-----------------------|
| Any purchase, to compare with | +0.4% | +1.4% (t 4.8) | -0.3% |
| Thinly traded (under 1 MSEK a day) | +1.7% (t 3.3) | +2.2% (t 5.0) | -0.8% |
| Within 10% of the high | +1.7% (t 3.0) | +2.3% (t 4.2) | +0.9% |
| Buyer's earlier purchases did well | +2.2% (t 2.2) | +1.4% (t 2.9) | -0.1% |
| Up over six months | +0.8% (t 2.2) | +1.6% (t 4.3) | +0.1% |
| Price is below what the insider paid | +0.9% (t 2.2) | +1.1% (t 2.3) | -0.6% |
| Good record, on the exchange | +2.0% (t 2.1) | +1.4% (t 2.6) | -0.1% |

Two pass: within 10% of the high, and barely, up over six months. Both describe the share rather than the insider, and rising shares tend to go on rising. Compared with *all* shares within 10% of their high, the purchases gave +0.9% (t 1.9) in 2022-2026, and -0.4% after costs. Up over six months gave -0.1% after costs. That is mostly the share, not the insider.

## Two models

A linear model and a small set of decision trees weighed 29 facts about each purchase together. They learned from 2016-2021 only and then ranked the purchases of 2022-2026.

| Purchases in 2022-2026 | Against similar shares | After costs | Beat them |
|------------------------|------------------------|-------------|-----------|
| All | +1.4% (t 4.8) | -0.3% | 50% |
| Linear model, top fifth | +1.8% (t 2.7) | +0.2% | 51% |
| Linear model, bottom fifth | +0.8% (t 1.5) | -0.9% | 48% |
| Trees, top fifth | +2.7% (t 4.0) | +1.0% | 54% |
| Trees, bottom fifth | +0.8% (t 1.2) | -1.3% | 47% |

The trees did best, so they were tested harder:

- **Is it luck?** 100 models trained on shuffled returns gave +1.2% in the middle; 1 of 100 did as well as the real one.
- **Is it only the kind of share?** Against the 20 shares most alike that evening that no insider had bought for a month: +2.2% (t 3.0), +0.5% after costs, and 52% did better.
- **Does it last?** +4.2% in 2022, +2.5% in 2023, +4.0% in 2024, +2.0% in 2025 and +1.2% so far in 2026. After costs, 2026 is negative.

The trees mostly pick shares near their high, with little trading, where the price has not yet risen above what the insider paid.

## Why it is not in the report

Half of the purchases it picks still do worse than similar shares, what is left after costs is smaller than the guess at the costs, and 2022-2026 was not completely fresh: the first score test had already shown how some of these facts did in those years. A "strong" label would promise more than that.

The fair test is purchases nobody has seen yet. From late 2027, fetch new data and run the model on purchases from 23 December 2026:

```powershell
uv run python scripts/backtest_insiders.py fetch
uv run python scripts/backtest_insiders.py prices       # delete output/backtest/prices first to get new days
uv run python scripts/research_insiders.py features
uv run --with scikit-learn python scripts/research_insiders.py models --since 2026-12-23
```

If the top fifth again beats its twins after costs, it is worth showing.

The other countries can be run again too; `backtest_markets.py` starts with the list of its steps. The US download needs a contact address in the `SEC_CONTACT` environment variable, which the SEC asks of automated clients.

## Other countries

The same 45 rules and the same model were tried on four more markets, with the same way of judging (`scripts/backtest_markets.py`). The purchases come from the exchanges' announcements for Norway, Denmark and Finland, and from the SEC's Form 4 data for the US, where only directors' and officers' purchases count and those under a plan set up beforehand are left out.

| Market | Years | Companies | Any purchase, 60 days | After costs | Rules that passed |
|--------|-------|-----------|-----------------------|-------------|-------------------|
| Norway | 2016-2026 | 214 | +1.0% (t 1.9) | -0.6% | None of the 4 that went on to the check |
| Denmark | 2016-2026 | 56 | +1.9% (t 2.9) | +0.9% | Within 10% of the high; up over six months |
| Finland | 2016-2026 | 112 | +0.2% (t 0.4) | -1.7% | None went on to the check |
| US | 2006-2026 | 3,516 | +1.5% (t 7.9) | +0.4% | Most, since purchases as such do well there |

In the US the rules were compared on 2006-2015 and checked on 2016-2026. Three did clearly better than purchases in general in both periods, after costs:

| Rule, US | 2006-2015 | 2016-2026 | 2016-2026 after costs |
|----------|-----------|-----------|-----------------------|
| Any purchase, to compare with | +1.5% (t 8.9) | +1.5% (t 5.2) | +0.4% |
| CFO bought | +3.0% (t 4.0) | +3.3% (t 6.2) | +2.2% |
| Price is below what the insider paid | +2.5% (t 7.3) | +2.6% (t 4.4) | +1.5% |
| Buyer's earlier purchases did very well (+5%) | +2.7% (t 4.7) | +2.6% (t 5.7) | +1.4% |

The CFO rule does not travel: +1.1% in Sweden (t 2.2, and only +0.2% in 2016-2021) and -0.2% in the other three Nordic countries. Companies there are few and the CFOs who buy are fewer, 368 cases in ten years.

### The Swedish model abroad

This is the fairest test of the model so far: it learned from Swedish purchases of 2016-2021 and nothing was adjusted. Its picks are the purchases it ranks above the level of its top fifth in Sweden. *Twins* are the 20 shares most alike that evening that no insider had bought for a month.

| Picks | Purchases | Against similar shares | After costs | Against twins | After costs | Beat similar shares |
|-------|-----------|------------------------|-------------|---------------|-------------|---------------------|
| Norway, Denmark, Finland | 454 | +2.3% (t 2.9) | +0.1% | +1.8% (t 2.4) | -0.5% | 55% |
| US | 3,429 | +3.6% (t 9.5) | +1.9% | +2.9% (t 8.7) | +1.3% | 57% |

- In the US its picks did better than similar shares in 20 of 21 years, and as well in shares that trade a lot (+3.5% above 10 MSEK a day).
- In the Nordic countries it was behind in three of eleven years: 2022, 2023 and 2026.
- The fifth it ranks lowest did worse than similar shares in the Nordic countries (-0.8%) and no better than other purchases in the US.

So the pattern it found, purchases near the high, with little trading, at a price the insider has not yet gained on, is not a Swedish accident. It is still too small in the Nordic markets to pay for buying and selling.

## Limits

- Abroad the missing companies matter more. Yahoo has prices for only 4,600 of the 12,900 US symbols in the filings: about a quarter of the CFO purchases in 2006 and three quarters of those in 2026 could be used. Comparing with other shares from the same set takes care of most of it, and the later years, where little is missing, look as good as the earlier ones.
- The Nordic announcements are free text. Trades that could not be read are left out, and so are prices more than a third away from the market's.
- The US figures cover 45 rules tried on 37,909 purchases, so even small differences give high t-values. Look at the size, not only at t.

- 45 rules and two models are counted here. A handful of other model settings were tried while checking the trees; they gave between +1.4% and +3.2%.
- Yahoo has no prices for many companies that have left the market.
- Purchases by three or more insiders at the same price on the same day are left out (share programmes, share issues). An earlier run with them included gave the same conclusions.
- Report dates, profit warnings and short interest at the time are not known; large one-day moves stand in for news.

## All rules on 2016-2021

Best first by t-value; returns over 60 trading days against similar shares.

| Rule | Purchases | Return | t | After costs |
|------|-----------|--------|---|-------------|
| Thinly traded (under 1 MSEK a day) | 1,421 | +1.7% | 3.3 | -1.3% |
| Within 10% of the high | 1,436 | +1.7% | 3.0 | +0.2% |
| Buyer's earlier purchases did well | 624 | +2.2% | 2.2 | +0.8% |
| Up over six months | 2,403 | +0.8% | 2.2 | -0.8% |
| Price is below what the insider paid | 1,841 | +0.9% | 2.2 | -0.8% |
| Good record, on the exchange | 569 | +2.0% | 2.1 | +0.7% |
| Buyer's earlier purchases did very well (+5%) | 359 | +2.1% | 2.0 | +0.7% |
| Published within a day | 3,257 | +0.6% | 1.9 | -1.1% |
| Rose 10% or more in a month | 900 | +1.5% | 1.9 | -0.4% |
| Under 100,000 SEK | 934 | +1.1% | 1.8 | -0.9% |
| Bought on the exchange | 3,611 | +0.4% | 1.7 | -1.2% |
| Board members only | 1,442 | +1.0% | 1.7 | -0.7% |
| No other insider sold in three months | 2,954 | +0.4% | 1.5 | -1.3% |
| Any purchase | 4,091 | +0.4% | 1.5 | -1.2% |
| Buyer had not bought for four months | 3,330 | +0.4% | 1.4 | -1.2% |
| 3+ insiders in a month | 892 | +0.5% | 1.0 | -0.9% |
| Insider in person, not a relative or company | 3,433 | +0.3% | 1.0 | -1.3% |
| Two or more kinds of managers | 399 | +0.9% | 0.9 | -0.6% |
| More than a day's trading in the share | 1,178 | +0.6% | 0.8 | -1.7% |
| Chair bought | 241 | +1.5% | 0.8 | -0.3% |
| Buyer sold within the last year | 742 | +0.5% | 0.7 | -1.1% |
| CEO and CFO both bought | 254 | +1.0% | 0.7 | -0.4% |
| Three times the buyer's usual amount | 764 | +0.5% | 0.6 | -1.2% |
| 2+ insiders in a week, up over six months | 724 | +0.3% | 0.6 | -1.1% |
| CEO or CFO, large for the share, on the exchange | 344 | +0.6% | 0.6 | -1.8% |
| 2+ insiders in a week | 1,330 | +0.3% | 0.5 | -1.3% |
| 5 MSEK or more | 756 | +0.6% | 0.5 | -0.8% |
| Buyer's first purchase ever | 1,449 | +0.2% | 0.4 | -1.4% |
| 5+ insiders in a month | 242 | +0.4% | 0.4 | -0.9% |
| CEO bought | 1,154 | +0.2% | 0.3 | -1.5% |
| After a one-day rise of 8% or more | 719 | +0.3% | 0.3 | -1.6% |
| First insider purchase in a year | 380 | +0.3% | 0.2 | -1.6% |
| CFO bought | 597 | +0.2% | 0.2 | -1.4% |
| 2+ insiders in a week, on the exchange, no sellers | 854 | +0.0% | 0.1 | -1.5% |
| Well traded (10 MSEK a day or more) | 1,395 | -0.1% | -0.2 | -0.6% |
| First in a year, by a manager | 155 | -1.0% | -0.5 | -2.7% |
| 3+ insiders in a week | 522 | -0.4% | -0.5 | -1.8% |
| Up over six months, down over the month | 1,134 | -0.3% | -0.6 | -1.9% |
| CEO or CFO, after a 10% fall in a month | 383 | -1.3% | -0.9 | -3.0% |
| After a one-day fall of 8% or more | 615 | -0.8% | -0.9 | -2.6% |
| Buyer buys month after month | 164 | -1.7% | -1.1 | -3.7% |
| First in a year, up over six months | 210 | -1.3% | -1.2 | -3.1% |
| Fell 20% or more in a month | 357 | -2.1% | -1.3 | -3.8% |
| 2+ insiders in a week, after a one-day fall | 248 | -1.4% | -1.4 | -2.9% |
| 40% or more below the high | 684 | -1.8% | -1.4 | -3.9% |
| Fell 10% or more in a month | 911 | -1.4% | -1.6 | -3.1% |
