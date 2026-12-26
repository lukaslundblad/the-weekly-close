# Metrics glossary

<!-- Generated from src/weekly_close/report/glossary.toml by `uv run python -m weekly_close.report.glossary`. Edit the TOML, not this file. -->

What each number in the report means, in plain words, and what it does not tell you. The data comes from Yahoo Finance via yfinance; when a value is missing there, the report shows `N/A`.

> These are descriptions of the numbers, not signals to buy or sell.

## Market overview

| Term | Meaning |
|------|---------|
| **OMXS30** | Index of the 30 most traded shares on Nasdaq Stockholm. A quick read on the Swedish market as a whole. |
| **S&P 500** | Index of 500 large US companies. Used as the "rest of the world" reference. |
| **Today / 1 week / 6 months / This year** | Price change from the close at the start of the period to the latest close, as a percentage. Uses Yahoo's adjusted prices, so splits and dividend payouts do not show up as drops. In a finished week, 1 week counts from the last close of the week before, also when a holiday made the week shorter. This year counts from the last close of the year before. |

## Swedish rates

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Riksbank policy rate** | The rate the central bank sets; it steers what banks charge each other and, through them, loan and mortgage rates. | Changes only at the Riksbank's meetings, so "0 bp" most weeks is normal. |
| **Treasury bill, 3 months** | What the Swedish state pays to borrow for three months: the short market rate, which follows where investors expect the policy rate to go. | Moves ahead of the policy rate when markets expect a change. (STIBOR, the banks' own rate, is no longer published in the Riksbank's free data.) |
| **Government bond, 2 and 10 years** | What the Swedish state pays to borrow for two and ten years. Higher yields make future profits worth less today, which weighs most on property and growth stocks. | 1 bp (basis point) is 0.01 percentage points. |

## Performance and price

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Last close** | The price when the exchange last closed, in the stock's own currency. | On a weekend or holiday this is the last trading day's price. |
| **52-week range** | Lowest and highest price over the past year. | Shows where today's price sits in the year, not where it is going. |
| **Average volume** | Shares traded per day, on average. | Low volume means bigger price jumps on small trades. |

## Valuation

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **P/E ratio** | Price divided by the last 12 months' earnings per share: what you pay for one unit of yearly profit. | Not meaningful when earnings are negative or unusually low for one year. Compare within the same industry. |
| **Forward P/E** | The same, but using what analysts expect the company to earn per share over the next 12 months. | Only as good as the estimates. Not shown when fewer than two analysts follow the company, when they expect a loss, or when the company reports in another currency than the share's. |
| **PEG ratio** | P/E divided by the expected yearly earnings growth (in percent). Around 1 means the P/E roughly matches the growth. | Depends on a growth forecast; often missing for Swedish stocks. |
| **EPS** | Earnings per share over the last 12 months. | One-off items can make it jump. |
| **Dividend yield** | Yearly dividend divided by the share price. | Based on past dividends; a falling price raises the yield. |
| **Dividend per share and its trend** | All dividends of a calendar year per share, by ex-dividend day, compared with the year before. The ex-dividend day is the first day a buyer no longer gets the coming payment. | A one-off extra dividend is kept apart when it stands out; Yahoo does not mark them, so one can be missed. Boards propose dividends once a year; nothing is promised. |
| **Buybacks** | What the company spent on its own shares in its latest financial year, less what it sold, divided by its market value today. Shown from 0.5%; smaller amounts mostly cover shares handed to employees. | Last year's figure: a programme may have ended since, or only just begun. Bought at a high price, buybacks can cost the owners more than they give. |
| **EV/EBIT** | Enterprise value (market cap plus debt minus cash) divided by operating profit (EBIT) over the last 12 months, or the last year when Yahoo has no 12-month figure. The price of the whole business, debt included, per unit of operating profit. | Harder to flatter than P/E, and comparable between companies with different debt. Not shown for a loss, for banks and insurers (their cash is mostly customers' money), or when the accounts are in another currency than the share price. |
| **Market cap** | Share price times the number of shares: the market's price tag on the whole company. | `B` = billion, `T` = trillion, in the stock's currency. |

## Profitability

From the last full year's annual report as Yahoo has it, so these change once a year.

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Gross profit to assets** | Gross profit (sales minus the direct cost of what was sold) divided by total assets. How much basic profit the company makes from everything it owns. | Research finds it predicts returns about as well as cheapness measures do. Compare within an industry: software needs few assets, steel many. |
| **ROIC** | Return on invested capital: operating profit after tax divided by the money invested in the business (debt plus equity, minus cash). Above the cost of capital, often around 8 to 10%, means growth creates value. | Uses the year's effective tax rate (20.6%, the Swedish rate, when it can't be worked out). Not meaningful for banks and investment companies. |
| **Operating margin** | Operating profit divided by sales, with the change on the year before in percentage points (pp). | The trend matters more than the level: margins differ a lot between industries. |

## Balance sheet and cash

Also from the last full year's annual report (and the year before, for the F-score).

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Piotroski F-score** | Nine yes/no checks, latest year against the one before: profit on assets above zero and rising, operating cash flow above zero and above profit, less long-term debt to assets, a better current ratio, no new shares, a higher gross margin and higher sales per unit of assets. 8 to 9 is strong, 0 to 2 weak. "6/8" means only eight checks could be made. | Designed to tell winners from losers among cheap stocks. Shown only when at least seven checks can be made. |
| **Net debt / EBITDA** | Debt minus cash, divided by a year's operating profit before depreciation: roughly how many years of profit would pay off the debt. "Net cash" means more cash than debt. | Above about 3 is a lot for most industries; property companies and utilities run higher on purpose. Not shown for banks and insurers, like the other measures built on cash and debt. |
| **Interest cover** | Operating profit (EBIT) divided by interest paid. 4.0x means profit covers the interest four times. | Below about 2x leaves little room if profit falls or rates rise. |
| **Free cash flow yield** | Free cash flow (cash from operations minus investments in the business) divided by the market value. | One year's cash flow can swing with large investments; look at it next to the operating margin. |
| **Dividend cover (free cash flow)** | Free cash flow divided by dividends paid. Above 1x means the dividend was paid from the year's cash. | Below 1x for several years means the dividend is funded by debt or savings. |
| **First look** | Shown the first week a stock is on the watchlist: sales, operating margin and net profit for the financial years Yahoo has (usually four), the change in the number of shares, and up to five years of price moves with dividends, next to the home index. | The index is counted without its dividends (Oslo's includes them), which flatters the share by a few percentage points a year. After a split the share count is left out. |
| **Similar companies** | The stock's price measures next to those of three to six companies in the same business, and the middle (median) of them. P/E and EV/EBITDA (enterprise value over operating profit before depreciation) for most companies; price to book for investment companies; P/E and price to book for banks, insurers and property companies. Within 10% of the middle counts as about the same. | No two companies are the same, and a higher price often comes with higher margins or growth, which is why those stand next to it. A few unusual companies can move the middle. |

## Momentum

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Momentum (12 months, skipping the last month)** | Price change from 12 months ago to 1 month ago. Stocks that rose over the past year have tended to keep doing better than others for a while. | The latest month is left out on purpose: very recent winners tend to give some of it back. Momentum can turn sharply when the market does. |

## Risk

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Beta** | How much the stock tends to move when its home market moves (the Stockholm index for Swedish shares), from weekly closes over about a year and a half. 1 = like the market, above 1 = more, below 1 = less. | Only the part of the swings that follows the market: a share can have a low beta and still be bumpy, so read it with the volatility. Based on the past. |
| **Volatility** | How much the price swings from day to day over the last 6 months, scaled to a yearly rate (the standard deviation of daily returns times the square root of 252). | Below about 20% is calm for a single stock, above about 35% is bumpy. It counts rises and falls alike, and says nothing about direction. |
| **Largest fall from a high** | The biggest drop from a peak to a later low over the last 6 months, as a percentage of the peak. | What someone who bought at the worst moment would have been down at most. A past fall does not predict the next one. |

## Earnings and estimates

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Earnings surprise** | How far the latest quarter's earnings per share beat or missed the analysts' average estimate, as a percentage of the estimate. | Surprises against analysts' forecasts have been followed by a drift in the same direction for weeks. A beat on a low estimate says less than it seems. |
| **Estimate revisions** | How many analysts raised or cut this year's EPS estimate in the last 30 days, and how much the average estimate moved in 90 days. | Many smaller Swedish companies have few or no analysts, so the section is often missing. |

## Ownership and analysts

| Term | Meaning |
|------|---------|
| **Institutional ownership** | Share of the company held by funds, pension funds and other institutions. |
| **Insider ownership** | Share held by board members, managers and large owners close to the company. |
| **Insider transactions** | Recent purchases and sales by insiders, as reported to Yahoo. |
| **Analyst ratings** | How many analysts currently say buy, hold or sell, from the latest month Yahoo has. |
| **Earnings calendar** | Upcoming dates when the company is scheduled to publish results. |

## Insider purchases and short interest

From Finansinspektionen (FI), the Swedish financial regulator, which publishes both registers free of charge. Matched to each stock by company name; a stock FI lists under a different name shows nothing.

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Insider purchases** | Shares bought by people in leading positions (board, CEO, CFO and other senior managers) or people close to them, published in the last 30 days by FI. Trades tied to share programmes are left out, as are purchases three or more insiders made on the same day at the same price, and one insider's purchases on the same day are added up. | Research finds insider purchases tell more than sales: people sell for many reasons (taxes, a house) but buy for one. The effect is small: in our own test on Swedish shares since 2016 it was a percent or two over the next months, before trading costs. Insiders only have to report once their trades pass EUR 20,000 in a year. |
| **Cluster buy** | Two or more different insiders bought shares in the same 30 days. | American studies find that this says more than a single buyer. Our own test on Swedish shares since 2016 did not, so read it as a fact, not as a stronger signal. New ones are also listed in "The week in two minutes". |
| **Short interest** | The share of the company's stock that investors have borrowed and sold, betting the price will fall: the sum of all positions of 0.1% or more reported to FI. The change is on the previous week's report. | Heavily shorted stocks have tended to do worse than lightly shorted ones. Positions below 0.1% need not be reported, so "below 0.1%" can still mean some short selling. |

## Scorecard and signals

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Scorecard** | Five rows, each 1 to 5, saying where a stock ranks **within your watchlist**: Value (cheaper on EV/EBIT and P/E), Quality (gross profit to assets, ROIC, operating margin), Momentum (12-1 month momentum, 6-month change), Sentiment (insiders buying, low and falling short interest), Risk (volatility and the largest fall from a high; 5 is the bumpiest). "Up from 3" compares with the last stored week. | A rank among your own stocks, not the market. With fewer than three stocks that have a number, the row is not ranked, and investment companies get no Value score, since their profit mostly follows the value of what they own. A high score is a description, not a reason to buy: tested on Swedish shares since 2016, the 5s in a list of ten did better than the 1s only about half the time ([the test](scorecard-test.md)). |
| **Signals this week** | Events only: a share split, an insider purchase published in the last seven days, a cluster buy, short interest moving 0.3 pp or more, a weekly move at least twice the stock's usual weekly move, a new 52-week high or low, a financial report published in the last seven days. | A quiet week has none, and that is normal. |
| **Your thesis** | Your own reason for following the stock, written after `\| thesis:` on its line in `watchlist.txt`, with an optional rule after `watch:` (for example `operating_margin > 6% and pe < 15`) that the report checks every week: Holds, Broken or Not checked. | The report only checks the rule you wrote; it never turns it into a buy or sell call. |

## Sector lenses

Shown only for investment companies, property companies and banks, when the AI outlook runs and the company's latest financial report text is available. The AI reads the figures from the report and must quote the sentence each one comes from; a figure whose quote is not in the report is dropped.

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Net asset value (NAV) per share** | For an investment company: the value of its holdings minus debt, per share. The share often trades at a discount to it (*substansrabatt*). | The discount is the valuation question for these companies; P/E says little. NAV is from the last report, the price is today's. |
| **Loan-to-value** | A property company's debt as a share of its properties' value. | Above about 50% leaves little room if property values fall. |
| **Interest coverage** | Operating profit divided by interest costs, as the company reports it. | Below about 2x is tight; banks' loan terms often require more. |
| **Long-term NAV per share (EPRA NRV)** | A property company's net asset value per share by the industry standard, before deferred tax. | Compare the price with it, as for investment companies. |
| **CET1 capital ratio** | A bank's core capital as a share of its risk-weighted assets. | Swedish banks run well above the regulatory minimum; a falling ratio matters more than the level. |
| **Cost/income ratio** | A bank's costs as a share of its income. Lower is more efficient. | Swedish banks are typically around 35 to 50%. |
| **Credit loss level** | Loan losses as a share of lending, per year. | Near zero in good times; watch for it rising. |
| **Return on equity** | Profit as a share of the shareholders' equity. | The main profitability measure for banks. |

## AI outlook

The optional outlook is written by a language model from the numbers, news and press releases above. It appears under the heading *AI outlook*, and its first lines as *AI summary* on the web edition's stock cards. It can be wrong. When the model is unavailable, a short rule-based summary is shown instead.
