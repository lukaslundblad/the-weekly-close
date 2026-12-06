# Metrics glossary

What each number in the report means, in plain words, and what it does not tell you. The data comes from Yahoo Finance via yfinance; when a value is missing there, the report shows `N/A`.

> These are descriptions of the numbers, not signals to buy or sell.

## Market overview

| Term | Meaning |
|------|---------|
| **OMXS30** | Index of the 30 most traded shares on Nasdaq Stockholm. A quick read on the Swedish market as a whole. |
| **S&P 500** | Index of 500 large US companies. Used as the "rest of the world" reference. |
| **Today / 1 week / 6 months** | Price change from the close at the start of the period to the latest close, as a percentage. Uses Yahoo's adjusted prices, so splits and dividend payouts do not show up as drops. |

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
| **Forward P/E** | The same, but using analysts' estimate of next year's earnings. | Only as good as the estimate. |
| **PEG ratio** | P/E divided by the expected yearly earnings growth (in percent). Around 1 means the P/E roughly matches the growth. | Depends on a growth forecast; often missing for Swedish stocks. |
| **EPS** | Earnings per share over the last 12 months. | One-off items can make it jump. |
| **Dividend yield** | Yearly dividend divided by the share price. | Based on past dividends; a falling price raises the yield. |
| **EV/EBIT** | Enterprise value (market cap plus debt minus cash) divided by operating profit (EBIT) over the last 12 months, or the last year when Yahoo has no 12-month figure. The price of the whole business, debt included, per unit of operating profit. | Harder to flatter than P/E, and comparable between companies with different debt. Not shown for a loss, for banks (no EBIT), or when the accounts are in another currency than the share price. |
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
| **Net debt / EBITDA** | Debt minus cash, divided by a year's operating profit before depreciation: roughly how many years of profit would pay off the debt. "Net cash" means more cash than debt. | Above about 3 is a lot for most industries; property companies and utilities run higher on purpose. |
| **Interest cover** | Operating profit (EBIT) divided by interest paid. 4.0x means profit covers the interest four times. | Below about 2x leaves little room if profit falls or rates rise. |
| **Free cash flow yield** | Free cash flow (cash from operations minus investments in the business) divided by the market value. | One year's cash flow can swing with large investments; look at it next to the operating margin. |
| **Dividend cover (free cash flow)** | Free cash flow divided by dividends paid. Above 1x means the dividend was paid from the year's cash. | Below 1x for several years means the dividend is funded by debt or savings. |

## Momentum

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Momentum (12 months, skipping the last month)** | Price change from 12 months ago to 1 month ago. Stocks that rose over the past year have tended to keep doing better than others for a while. | The latest month is left out on purpose: very recent winners tend to give some of it back. Momentum can turn sharply when the market does. |

## Risk

| Term | Meaning | Keep in mind |
|------|---------|--------------|
| **Beta** | How much the stock tends to move when the market moves. 1 = like the market, above 1 = more, below 1 = less. | Measured against a US index by Yahoo, and on past data. |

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
| **Insider purchases** | Shares bought by people in leading positions (board, CEO, CFO and other senior managers) or people close to them, published by FI in the last 14 days. Trades tied to share programmes are left out. | Research finds insider purchases tell more than sales: people sell for many reasons (taxes, a house) but buy for one. Insiders only have to report once their trades pass EUR 20,000 in a year. |
| **Cluster buy** | Two or more different insiders bought shares in the same 14 days. | The strongest form of the signal, and also highlighted in "The week in two minutes". |
| **Short interest** | The share of the company's stock that investors have borrowed and sold, betting the price will fall: the sum of all positions of 0.1% or more reported to FI. The change is on the previous week's report. | Heavily shorted stocks have tended to do worse than lightly shorted ones. Positions below 0.1% need not be reported, so "below 0.1%" can still mean some short selling. |

## AI outlook

The optional outlook is written by a language model from the numbers, news and press releases above. It appears under the heading *AI outlook* and can be wrong. When the model is unavailable, a short rule-based summary is shown instead.
