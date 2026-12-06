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

The optional outlook is written by a language model from the numbers, news and press releases above. It appears under the heading *AI outlook* and can be wrong. When the model is unavailable, a short rule-based summary is shown instead.
