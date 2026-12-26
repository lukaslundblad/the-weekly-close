# Insider purchases: the signal, the test and the daily alert

What the report and the alert show about insiders buying shares, what a backtest says it is worth, and how to turn the alert on.

## What is shown

People in leading positions report their trades in their own company. In Sweden, Finansinspektionen (FI) publishes them in a register. In Norway, Denmark and Finland each trade is an announcement on the exchange ([below](#norway-denmark-and-finland)). The report covers Sweden and the alert all four. Both count **purchases of shares** published in the last 30 days, and leave out:

- sales, gifts, subscriptions in share issues, options and other instruments;
- trades tied to a share programme, and shares received at no price;
- purchases that three or more insiders made on the same day at the same price: a share programme, an allotment in a listing or share issue, or one deal split between them. Companies often leave FI's programme column empty, and eleven managers getting programme shares would look like eleven insiders choosing to buy. The price of this rule is that a block of shares three insiders bought together is left out too;
- reports that were later revised or cancelled.

One insider's purchases on the same day are added up. The stock's section says how many insiders bought, for how much, whether the CFO, CEO, deputy CEO or chair is among them, how far the price is below its 52-week high and how it has moved since the first purchase was published. Purchases published in the last seven days also appear under "Signals this week"; older ones stay in the stock's section only.

There is **no score**, for the reason below.

### Norway, Denmark and Finland

For a ticker ending in `.OL`, `.CO` or `.HE`, the purchases come from Oslo Børs' NewsWeb or Nasdaq's company news, both free to read. **They are only in the daily alert, not in the report:** Oslo Børs' [copyright notice](https://newsweb.oslobors.no/disclaimer) allows private use only, and the report is published on the web, while the email goes to you alone. Nasdaq's [general terms](https://www.nasdaq.com/legal) allow personal use but forbid automated collection; they don't say whether the company news service is covered. `nordic_insiders.py` lists an exchange's announcements of managers' transactions once per run and `insider_notices.py` reads the ones from that company: the standard EU form, Norway's KRT-1500 form, and sentences such as "has today acquired 1,351 shares at a price of NOK 458.50 per share". The same things are left out as in Sweden.

Reading text is less certain than a register, so:

- a trade it can't make sense of is left out, never guessed;
- some Danish forms give the total where the price per share belongs; the share's own price tells which it is;
- many Danish companies publish the trade only as an attached PDF. `insider_forms.py` reads the form in it, and uses a trade only when its prices and volumes agree with the form's own total. When an insider sells the same number of shares as another buys in the same announcement, the shares only moved between their own companies, and it is left out;
- what still can't be read, such as a scanned page, is linked to in the alert, since it may be a purchase or a sale;
- an exchange that does not answer is asked again on the next run.

Other countries are not covered; for US shares on the watchlist, Yahoo's short list of insider trades is still shown.

### American finance chiefs, outside the watchlist

The report can also list American companies whose finance chief (CFO) bought shares in the last seven days. They are ideas to look into, shown apart from the watchlist. This is the one insider signal that held up well in the [research](insider-research.md#other-countries), and only in the US.

- **Counted:** purchases in the market by a CFO, reported on the SEC's Form 4. Left out are trades under a plan set up beforehand, purchases three or more insiders made at the same price on the same day, shares that trade for less than about 1 MSEK a day, and prices more than a third away from the market's.
- **Shown:** the eight largest, with the sum, the price paid, the price now and a link to the filing.
- **What to expect:** in the test, such shares did on average 3.2% better than similar ones over 60 trading days in 2006-2026 (t 6.7), about 2.4% after a rough guess at trading costs. 53% did better, so almost half did not. Half or more of the American companies in the older filings are missing from the test because Yahoo has no prices for them.

The SEC only answers automated readers that give an email address. The Sunday run uses the one the report is sent from, the secret `WEEKLY_CLOSE_SMTP_USER`, so nothing extra has to be set up; without it the list is left out. On your own computer, set the environment variable `SEC_CONTACT`. The address is sent to sec.gov and to no one else for this. About 800 filings a day are read one by one, which takes about ten minutes beside the rest of the report, and more in busy weeks. After 20 minutes the report goes on without waiting: the newest days are shown and the list says that it may miss some.

## Does it work? The backtest

Published research, mostly American, says some purchases tell more than others: several insiders at once, a CFO or CEO, a large amount, a price far below its high, a small company. A score was built on that and tested before being shown.

`scripts/backtest_insiders.py` scores every day a company had a new purchase published, from July 2016 to December 2026, using only what was known that evening. It buys at the next day's open and compares the return with *peers*: the average share of about the same turnover over the same days. Each company counts once per 30 days in each group.

Return against peers after 60 trading days, in 708 shares (t above about 2 means it is unlikely to be chance):

| Purchases | 2016-2021 | 2022-2026 |
|-----------|-----------|-----------|
| Called strong by the score | -0.0% (t -0.0) | +1.1% (t 2.0) |
| Called worth watching | -0.3% (t -0.8) | +1.2% (t 3.8) |
| Ignored by the score | +1.7% (t 4.4) | +1.9% (t 6.0) |
| Any purchase | +0.4% (t 1.4) | +1.3% (t 4.3) |
| 3 or more insiders | +0.3% (t 0.5) | +1.3% (t 2.3) |
| CFO among the buyers | -0.0% (t -0.0) | +1.9% (t 3.6) |
| Price 40% or more below its high | -3.5% (t -2.2) | +0.9% (t 1.3) |
| No purchase: same companies, random days | +0.2% (t 0.6) | -0.1% (t -0.3) |

Share programmes and other joint purchases are left out here as in the report. Counting them changes little: "3 or more insiders" is then +0.1% (t 0.1) and +1.3% (t 2.6).

**What to take from it**

- **The score did not work.** Purchases it called strong did worse than those it ignored, in both periods. It was dropped.
- **No single factor from the research held up in both periods**, including several insiders buying and the CFO buying. A price far below its high was a *bad* sign in 2016-2021.
- **Insider purchases as such were a weak good sign**, clearer from 2022 onwards. The effect is about the size of the cost of trading a small Swedish share (often 1 to 3% there and back), and about half of the purchases were followed by a worse return than peers.

So a purchase is a reason to look closer at a company, not a reason to buy.

45 other rules and two models were tested after this. One model did better, too narrowly to build on yet, and it was tried on four other countries: [insider-research.md](insider-research.md).

**Limits.** Yahoo has no prices for many companies that have left the market, so they are missing; comparing with peers from the same set removes most, not all, of that bias. Dividends are left out on both sides. Shares trading for under 100,000 SEK a day are left out. A profit warning or a share issue at the same time is not taken into account.

Run it again with:

```powershell
uv run python scripts/backtest_insiders.py fetch    # FI's register since July 2016; slow, and can be stopped and resumed
uv run python scripts/backtest_insiders.py prices   # daily prices from Yahoo
uv run python scripts/backtest_insiders.py run      # the full tables, as Markdown
```

## The daily alert

`python -m weekly_close.insider_alert` emails new insider purchases in the watchlist's stocks, so they don't wait for Sunday. It leaves out one insider buying for less than 100,000 SEK, reports a purchase once (also when FI publishes a correction), and sends nothing on days without news. `--dry-run` writes the email to `output/insider_alert.eml` instead.

`.github/workflows/insider-alert.yml` runs it on weekday evenings. It is **off by default**. To turn it on, add the repository variable `INSIDER_ALERT_ENABLED` with the value `true` (Settings > Secrets and variables > Actions > Variables). It uses the weekly report's watchlist and email settings:

| Setting | Kind | Purpose |
|---------|------|---------|
| `INSIDER_ALERT_ENABLED` | variable | `true` turns the alert on |
| `WEEKLY_CLOSE_WATCHLIST` | variable | The watchlist, one ticker per line |
| `WEEKLY_CLOSE_SMTP_USER`, `WEEKLY_CLOSE_SMTP_PASSWORD`, `WEEKLY_CLOSE_EMAIL_TO` | secrets | The email account and recipients |
| `WEEKLY_CLOSE_WEB_URL` | variable | Optional; adds a link to the web edition |

GitHub starts scheduled runs late or not at all, so there are four a day. Each reports only what no earlier run has seen, so it doesn't matter which of them run. What has been seen is kept as hashes in the `insider-alert-state` artifact, since a public repository's artifacts can be downloaded by anyone signed in to GitHub. When Yahoo gives no name for a stock, it can't be looked up in the register; the evening's new purchases are then kept as unchecked for that place in the watchlist, and count as new when the name is back. For stocks in Oslo, Copenhagen and Helsinki the numbers of all announcements on the three exchanges are kept, so they don't tell which stock is on the watchlist either. If FI or the mail server doesn't answer, the run fails and the next one tries again. To check that it works, start it by hand under Actions > Insider alert: without *Send* it only checks.
