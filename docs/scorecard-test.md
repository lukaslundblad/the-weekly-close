# Does the scorecard work?

Every stock gets five scores from 1 to 5: Value, Quality, Momentum, Sentiment and Risk. This is a test of whether a 5 has done better than a 1 afterwards, on Swedish shares since 2016.

## In short

- **In a list of ten stocks, hardly.** That is how the report uses the scores. The 5s did better than the 1s in 42 to 58% of the lists, depending on the score. A coin gives 50%.
- **Over the whole market, Momentum went with better returns.** Shares with a 5 beat those with a 1 by 3.3 percentage points over three months.
- **A high Risk score was a warning twice over:** those shares went on swinging almost three times as much as the calmest ones, and returned less.
- **Value, Quality and Sentiment are not proven.** Value looks promising but could only be tested from 2023.

So the scores describe a stock. They are no reason to buy or sell it, and the web edition says so next to them.

## The result

Average return over the next three months, against shares traded about as much:

| Score | Months | 1 | 2 | 3 | 4 | 5 | 5 minus 1 | First half | Second half | Meaningless scores do as well |
|---|---|---|---|---|---|---|---|---|---|---|
| Value | 40 | -0.6% | -0.5% | +1.7% | +0.7% | +2.4% | +2.9% (t 2.2) | +1.2% (t 1.1) | +4.7% (t 2.2) | 10% |
| Quality | 40 | -3.1% | -1.5% | +0.6% | +0.9% | -0.9% | +2.2% (t 0.9) | +6.4% (t 2.6) | -2.0% (t -0.6) | 51% |
| Momentum | 121 | -1.9% | -0.1% | -0.1% | +0.7% | +1.3% | +3.3% (t 3.3) | +4.3% (t 3.5) | +2.3% (t 1.7) | under 1% |
| Sentiment | 117 | -1.2% | -1.3% | -0.5% | +0.6% | +1.1% | +2.3% (t 1.5) | +0.1% (t 0.0) | +4.4% (t 2.2) | 17% |
| Risk (5 = bumpiest) | 121 | +0.6% | +1.1% | +1.2% | -0.8% | -2.6% | -3.2% (t -2.3) | -0.1% (t -0.0) | -6.2% (t -4.4) | 8% |

The same scores given within random lists of ten larger shares, 100 lists a month:

| Score | 5 minus 1 after three months | The 5s did better than the 1s in |
|---|---|---|
| Value | +1.9% (t 1.1) | 55% of the lists |
| Quality | +4.6% (t 1.9) | 58% of the lists |
| Momentum | +0.6% (t 0.6) | 50% of the lists |
| Sentiment | +0.9% (t 0.7) | 51% of the lists |
| Risk (5 = bumpiest) | -2.8% (t -2.2) | 42% of the lists |

**How to read it**

- The rule was set before the first run: the difference had to be positive with a t-value of at least 2 over all months, and positive in both halves. Momentum and Value pass it.
- **Value passes on paper only.** A check added afterwards gave every share some other share's scores. Such meaningless scores reached a t-value as large as Value's one time in ten, because 40 overlapping months are few. For Momentum it almost never happened.
- **Momentum fades where it would be used.** Among shares traded for at least 10 MSEK a day the difference is +2.0% (t 1.6), in lists of ten +0.6%, and in 2026 the 1s have done better.
- **Risk does what it says.** Shares with a 5 went on to swing at a yearly rate of 60%, those with a 1 at 22%. They returned less than the calm ones every year except 2020, when they did far better.
- With one or two stocks per score, what happens to a single company matters more than any pattern. That is why a list of ten shows so little.

## How it was done

On the last trading day of each month from August 2016, every Swedish share that trades for at least 1 MSEK a day (524 in all, about 270 a month) got its scores from the report's own code, using only what was known that evening. The return counts from the next day's close and includes dividends.

- **Prices, insider purchases and short positions** are used from the day they were public.
- **Yearly accounts** are used from four months after the year ended. Yahoo has the last four years only, so Value and Quality start in 2023.

## Limits

- Companies that have left the market are missing, both the bankrupt and the bought. That flatters low scores in some rows and hides good returns in others.
- Trading costs are not taken off. For a small Swedish share they are often 1 to 3% there and back, as large as most differences here.
- The report uses the last twelve months' profit for EV/EBIT and P/E; the test has yearly figures only. Accounts are as Yahoo shows them today, with any later corrections.
- Only short positions of 0.5% or more are public per holder back in time, while the report sees the total from 0.1%. Few shares get a Sentiment score of 1 (about four a month), so that row is the least certain.
- The other periods (1, 6 and 12 months) point the same way as three months for every row except Sentiment after one month; the script prints them.

Run it again with:

```powershell
uv run python scripts/backtest_insiders.py fetch    # the insider register, slow the first time
uv run python scripts/backtest_scorecard.py fetch   # shares, prices, accounts and short positions
uv run python scripts/backtest_scorecard.py run     # the tables, in about half a minute
```
