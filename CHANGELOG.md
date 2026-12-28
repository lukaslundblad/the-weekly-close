# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Tips:** every edition says which stocks on your list to buy and which to sell, by one fixed rule, with the reasons. The next edition says how they did against your whole list and OMXS30. A new page in the web edition keeps the running score and shows the backtest ([docs/tips-test.md](docs/tips-test.md)): after one week the tips are no better than chance, after three months there is a small pattern. Needs at least four stocks.
- **A Beginner mode button in the report itself**, at the top of every week's page: one click shows or hides the *What this means* notes, the **i** definitions and the word list, with no new run. The web edition remembers the choice from week to week in your browser. `--beginner` and `WEEKLY_CLOSE_AUDIENCE=beginner` now decide whether it starts on; for the Markdown report they work as before.
- **First look:** the week a stock is new on your list, its card says how sales, margin and profit have moved over the last years, whether there are more shares than before, and what the share has done in five years next to its home index. `weekly-close look VOLV-B.ST` prints the same before you add it.
- **Dividends:** a table with what each stock paid per share over the latest full year, the yield, whether that went up or down and for how many years in a row, and when it usually pays. Each stock's section adds the earlier years, the share of earnings paid out and the next ex-dividend day once it is announced. Beginner mode puts the change in plain words.
- **Buybacks** next to the dividends: what a company spent on its own shares last year, as a part of its market value.
- **Your holdings page** says what your shares pay in dividends a year, and when, and how spread out they are: the largest one's part, how much they swing together against one by one, and the two that move most alike.
- **The year:** the first report after New Year looks back at the year that ended: how many of your stocks rose, the whole list against OMXS30, the best and worst stock and week, and what each paid in dividends. All year round, each stock and index also shows its change so far this year.
- **Share splits:** a line under "Signals this week" when one of your stocks has split its shares, a reminder on the private holdings page to change your number of shares, and no false crash in the dashboard.
- **Similar companies:** each stock's price measures next to three to six companies in the same business, with their margins and growth, and one line on the card saying whether it is priced higher or lower than the middle of them. The companies are picked by hand for some stocks (`peers.toml`), can be set per stock in the watchlist (`peers: SAND.ST, METSO.HE` after the `|`), and are otherwise Nordic companies in the same Yahoo industry.
- **Results day:** an email the evening a stock reports, with the key numbers against expectations and last year, the share price's reaction and the figures from the press release. Off until `RESULTS_DAY_ENABLED` is `true` ([docs/results-day.md](docs/results-day.md)); see an earlier one with `python -m weekly_close.results_day --preview SECU-B.ST 2026-10-23`.
- **Results in the weekly report:** when a stock has reported during the week, its card and "Signals this week" say how the quarter compared with what analysts expected and how the share took it, instead of only naming the press release.
- **AI summary on the stock cards** (needs a free Gemini key): one or two sentences on what matters most for the company right now, marked as AI-written. Strengths, risks and outlook stay in the folded details. Without a key the cards look as before.
- **Insider purchases in Norway, Denmark and Finland, in the daily alert.** Stocks in Oslo, Copenhagen and Helsinki, such as Protector and Pandora, are now part of the insider alert, read from the exchanges' announcements and from the forms Danish companies attach as PDFs. What can't be read, such as a scanned page, is linked to. They are not in the report, which is on the web: Oslo Børs allows private use only ([docs/insider-signals.md](docs/insider-signals.md)).
- **American finance chiefs buying:** a short weekly list of American companies, outside your own stocks, whose CFO bought shares in the last seven days, with how well that has worked and how uncertain it is. Needs an email address the SEC can see; the Sunday run uses the one the report is sent from (`WEEKLY_CLOSE_SMTP_USER`) ([docs/insider-signals.md](docs/insider-signals.md)).
- Press releases for Swedencare and Protector Forsikring, read from the companies' own investor pages. Protector's routine notices of insider trades and bond interest are left out.
- **Does the scorecard work?** A backtest of the 1 to 5 scores on Swedish shares since 2016 (`scripts/backtest_scorecard.py`, [docs/scorecard-test.md](docs/scorecard-test.md)). Over the whole market, Momentum went with better returns and a high Risk score with worse ones. In a list of ten stocks, a 5 beat a 1 only about half the time, and the web edition now says so next to the scores.
- `weekly-close check-ai` tells in one sentence whether the Gemini key works, or why not. The Sunday run does the same check and writes the answer on its summary page.
- The insider research repeated on Norway, Denmark, Finland and the US ([docs/insider-research.md](docs/insider-research.md)).

### Changed

- **The top of the web edition** no longer says the index and watchlist figures twice, and the dates coming up use the full width in a quiet week.
- **The Sunday email** has the week's signals and the next results days, and names companies instead of tickers, as do the phone push, the list of editions, the feed and the dashboard.
- The AI outlook is written by Gemini 3.5 Flash-Lite, since Google shuts 3.1 Flash-Lite down on 2027-05-07. It is now told the company's name, today's date and the date of each news item, and no longer sees press releases older than 180 days.
- Requests to Gemini are spaced out to stay within the free tier's 15 a minute, and a "too many requests" answer is retried once after the wait Google asks for.
- Press releases published as PDFs are read without installing anything extra (`pdfminer.six` is now always installed).

### Fixed

- **Short interest:** the file that is read when the table on FI's page can't be used could never be downloaded, because FI answered every request for it with "not found".
- **Forward P/E** is now worked out from today's analyst estimates. Yahoo's own figure rests on old ones for some stocks: it said 76 for Saab when the estimates gave 39, and 36 for Epiroc. Without at least two analysts it is not shown.
- **Banks and insurers** no longer get EV/EBIT, net debt and cash flow measures that count their customers' money as their own. Protector looked like the cheapest stock on the list for that reason (EV/EBIT 5 with a P/E of 18).
- **Beta** compares each stock with its home market. Yahoo's compares with an American index and gave Saab 0.05, as if the share ignored the market.
- **Sales and operating margin** for companies where Yahoo has no total: Novo Nordisk's sales were counted twice over, which halved its margin.
- **Dividends of companies that report in another currency** are no longer called "cut" or "raised" when the exchange rate can explain the change. Equinor raised its dividend in dollars but was shown with a cut of 24% in kroner.
- **Web edition on tablets and small windows:** tables no longer run outside the page, and "Momentum" no longer breaks in two on the cards.
- **A notice of a coming report** ("Securitas AB to publish the Interim Report on October 23") is no longer taken for the report itself, and a report from the Friday before is not repeated the week after.
- **Quarterly results as the company states them:** operating profit is the one in the company's report (Yahoo's own version said -4.8B for Volvo Car's third quarter, the report -5.6B), and earnings per share are given both ways when analysts count without one-off items (Securitas 3.28 and 3.68).
- **Operating margin** is left out for a company with hardly any sales (Flat Capital showed -1,952,760%).
- **Dividend yield** is what the latest full year's dividends come to at today's price. Yahoo's multiplies the newest payment, which for Protector gave 3.8% instead of 4.2%.
- **Investment companies** such as Investor get no Value score: their profit, and so their P/E, mostly follows the year's change in what they own.

## [0.3.0] - 2026-12-27

### Changed

- New look for the web edition: the week in four numbers, "The week in two minutes" next to signals and coming dates, your stocks by company name in one table, world markets and Swedish rates in one section, and compact stock cards. It fits a phone without scrolling sideways. Missing metrics are listed in one line instead of as rows of "N/A", weeks without events show the next results days, and prices fetched before the market closed are marked as such. The archive and dashboard follow the same style.
- Insider purchases cover the last 30 days instead of 14, with one insider's purchases on the same day added up. "Signals this week", the two-minute summary and the phone push only mention those published in the last seven days.

### Added

- Press releases for companies that don't publish on Cision, such as BTS Group and Pandora, from Yahoo Finance's newswire list. Only releases that name the company up front are kept, and one sent through two newswires shows once.
- Press releases that no earlier report showed are marked **New**, like news items already were. The first report after this change marks none, since every release would count as new.
- **Insider alert:** a daily email when insiders buy shares in a stock on the watchlist, so it doesn't wait for Sunday. Nothing is sent on days without news. Off until the repository variable `INSIDER_ALERT_ENABLED` is `true` ([docs/insider-signals.md](docs/insider-signals.md)).
- Insider purchases say more: how many insiders bought and for how much in total, whether the CFO, CEO or chair is among them, how far the price is below its 52-week high and how it has moved since the first purchase was published.
- A backtest of insider purchases on Finansinspektionen's register since 2016 (`scripts/backtest_insiders.py`). A score built on published research did not pick better purchases on Swedish data, so the report shows facts and no score.
- Unexpected data can no longer take down more than the part it belongs to. Prices are checked and put in one shape as they arrive; each part of a stock (news, metrics, press releases, ...), each stock and each section fails on its own; and before anything is drawn, every value is checked against the type the report expects, so text, NaN or "Infinity" where a number should be becomes "N/A". The end of the report lists what is missing. If the new week's page itself can't be built, the publish run fails and the live site stays as it was.

### Development

- The new `Keep schedules alive` workflow stops GitHub from pausing the Sunday run after 60 days without activity in the repository.

### Fixed

- A press release about a coming quarter ("expects an increase in Q1 2027") is no longer listed as a financial report.
- "Recent news" shows news again. yfinance changed the shape of its news items, so every one was dropped and the section was missing for all stocks. News older than 30 days is left out.
- Weeks with a holiday: "1 week" counts from the last close of the week before (it was five trading days back, so Christmas week reached into the week before it), and the report is dated on the last day with prices instead of on the holiday.
- The Sunday edition is ready before 09:00 Stockholm time. GitHub started the single scheduled run up to 15 hours late, so the workflow now has a start every hour during the night and publishes once.
- "The week in two minutes" no longer disappears when one stock's prices can't be read: that stock is listed under "No price data this week" and the rest of the summary stays. The cause is fixed too: prices fetched through the fallback download came in a different table shape, which also made that stock's own section fail.
- "Signals this week" no longer says there was no insider buying when Finansinspektionen's register did not answer, names stocks that could not be checked, and makes clear it is about your stocks, not the world markets. A register timeout is tried once more, and an unavailable register no longer pulls the Sentiment score towards the middle.
- "6-month trend", volatility and the largest fall from a high covered over eight months of prices; they now use the same six months as the "6 months" change.
- Weekly share buyback notices no longer fill a stock's press releases and push out real news: those from the last 30 days are one line with the shares and the amount added up.
- Employee representatives in Finansinspektionen's insider register are no longer shown with their Swedish title.
- An earnings surprise or estimate change measured against an estimate near zero is put in words ("far below it") instead of as "an 808.4% miss".
- Insider roles from Finansinspektionen are in English again (its no-break spaces hid them from the translation, and made long roles run off a phone screen), and an invitation to a results presentation is no longer listed as a published report.
- An insider listed with and without a middle name no longer counts as two people, a board member who is also CFO is shown as CFO, and shares received for free no longer count as a purchase.
- Share programmes no longer look like several insiders choosing to buy: purchases made by three or more insiders on the same day at the same price are left out, since companies often report them without marking the programme.
- A stock Yahoo gives no company details for keeps its name and currency, and is still matched to Finansinspektionen's registers: both then come from Yahoo's price chart. The insider alert checks a stock again on the next run if that fails too, instead of missing its purchases.
- A change that rounds to zero is shown without a sign or colour ("0 bp" for a bond yield was orange, as if it had fallen).
- A failed email now says which step failed (connecting, logging in or sending) and the error type, instead of only the SMTP message, which for errors like "Connection unexpectedly closed" didn't say where it stopped. A failed Gmail login also names the two settings to check.

## [0.2.0] - 2026-12-18

### Development

- A public demo site: the new `Demo site` workflow builds the offline demo edition and publishes it to GitHub Pages on pushes to `main`, with a banner on every page saying the numbers are sample data (`WEEKLY_CLOSE_SITE_NOTICE`). It stands down if the real edition is published to GitHub Pages.
- The README leads with what the project is for, a link to the demo, badges and a small architecture diagram, and has an **Engineering highlights** section; install and configuration details moved to [docs/setup.md](docs/setup.md).
- The README shows an example report: two screenshots of the web edition built from the offline demo data.
- Dependencies: yfinance 1.8.0 (with curl_cffi 0.17), matplotlib 3.11.2, and `actions/deploy-pages` v5 in the Sunday workflow.
- Stricter lint: ruff now also checks bugbear (B), pyupgrade (UP) and simplify (SIM) rules; the code was updated to match (modern type hints, `datetime.UTC`, fewer nested `with` blocks). CI runs mypy on `src/` as a non-blocking check.

### Added

- `weekly-close open` and `weekly-close report --open`: add the report to the web edition and open it in the browser; the menu's "Generate report" does the same, and a new menu option opens the latest one. The pages now link to `index.html` files, so clicking around works when the site is opened from disk instead of showing folder listings.
- The web edition's stock cards show **Your thesis** (Holds or Broken), the **Sector lens** figures and, in beginner mode, the **What this means** notes on the card itself instead of folded away; the folded details no longer repeat the scorecard and thesis. A stock Yahoo has no name for uses the name from the watchlist.
- `scripts/demo_edition.py`: two demo weeks from fixed offline data (no network, no key), used to look at every output before handing a change over.
- Web edition stock cards: every stock leads with its name and ticker, last close and changes, a six-month trend line, one **What changed** line, the scorecard as dots (with arrows when a score moved) and this week's signals; the full details are one click away. Reports now keep the company's name.
- Scorecard for every stock: Value, Quality, Momentum, Sentiment and Risk, each 1 to 5 by rank within the watchlist, with "up from 3" when it moved since the last stored week. A **Signals this week** section near the top lists this week's events per stock (insider purchases and cluster buys, short interest moves, unusually large weekly moves, new 52-week highs or lows, financial reports), or says that nothing stood out.
- Weekly history of the numbers: each run stores every stock's close, metrics, short interest and insider buyers in `history/YYYY-WW.json` next to the seen-news file, and each stock gets a **What changed since week N** list (P/E or EV/EBIT moved 10% or more, margins and ROIC by a percentage point or more, momentum turning, insider buying starting). The Sunday workflow now keeps this state, the seen news and the short interest between runs, so its edition marks news correctly too.
- Thesis tracker: a watchlist line can end with `| thesis: <your idea>; watch: <rule>`, for example `watch: operating_margin > 6% and pe < 15`. Each report shows the thesis under **Your thesis** with every condition marked Holds, Broken or Not checked, and names stocks whose rule is broken in "The week in two minutes". Renaming a stock keeps its thesis.
- Balance sheet and cash measures for each stock, from yfinance's annual statements: Piotroski F-score (nine yes/no checks), net debt to EBITDA ("net cash" when cash exceeds debt), interest cover, free cash flow yield and dividend cover by free cash flow. They are explained in the glossary and passed to the AI outlook.
- Earnings and estimates for each stock (when Yahoo has analyst data): the latest quarter's EPS against the estimate ("a 9.1% beat"), and how many analysts raised or cut this year's estimate in the last 30 days, with the 90-day change in the average. `scripts/smoke_estimates.py` shows which watchlist stocks are covered.
- Optional phone push through ntfy: `python -m weekly_close.push` sends one notification per report listing unusual weekly moves, insider cluster buys and flagged world markets, and nothing in a quiet week. Off unless `WEEKLY_CLOSE_NTFY_TOPIC` is set; the Sunday workflow pushes after deploying when the secret exists.
- Swedish rates panel next to world markets: the Riksbank policy rate, the 3-month treasury bill and the 2- and 10-year government bond yields, with the week's change in basis points, from the Riksbank's free SWEA API (four calls per run, no key). `scripts/smoke_riksbank.py` checks it against live data.
- Atom feed for the web edition: `feed.xml` with the latest 20 weeks and their two-minute summaries, linked from every page. `WEEKLY_CLOSE_EDITION_URL` gives it absolute links.
- `scripts/smoke_press_coverage.py`: lists which watchlist companies have no (or only old) press releases on Cision, the first step towards a second source; [news-miner docs](docs/news-miner.md) record what MFN's feed offers and the open question of access.
- Private holdings page: list positions in `holdings.txt` (gitignored; `TICKER SHARES AVERAGE_PRICE`) and `python -m weekly_close.holdings` writes `holdings.html` next to the newest report, with each position's value, gain since purchase and change this week, and totals per currency. Holdings never enter the report data or the web edition.
- Web edition dashboard (`/dashboard/`): pick a measure and see every stock's value over all stored weeks as small charts, linked from the archive page.
- Sector lenses for investment companies (NAV per share and the discount to it), property companies (loan-to-value, interest coverage, EPRA NRV per share) and banks (CET1 ratio, cost/income, credit losses, return on equity). With the AI outlook on, the AI reads them from the latest financial report and quotes the sentence each figure comes from; a figure whose quote isn't in the report is dropped.
- Web edition: a static site with one page per week at `/YYYY-WW/`, an archive page and `/latest/`, built with `python -m weekly_close.web` ([docs](docs/web-edition.md)). Week pages get interactive price charts (1M / 3M / 6M, the close for any day on hover).
- Six-month sparklines in the "At a glance" table of the HTML page and the web edition; the report data now keeps each watchlist stock's daily closes.
- `Weekly publish` workflow: builds the web edition every Sunday and keeps the archive between runs, opens an issue when a run fails, and deploys to Cloudflare Pages or GitHub Pages only when a target is configured. Off until enabled.
- Press releases in the report: each stock gets a "Press releases" section with the company's own Cision releases from the last 30 days (or the latest one, if older), with financial reports marked. Releases are found by company name, since searching by ticker found nothing.
- `LLM_PROVIDER` setting (`gemini` or `none`, default `gemini`): `none` keeps the LLM off even when an API key is set. Providers sit behind a small interface, so another free provider can be added later.
- One automatic retry, after a short pause, when Gemini reports it is busy (503 / overloaded).
- One-off commands next to the interactive menu: `weekly-close report [--no-forecast] [--tickers ...]`, `list`, `add`, `remove`. `report` prints only the report's path, so a script or the planned scheduled run can pick it up.
- World markets section at the top of the report: 14 indices, currencies (USD/SEK, EUR/SEK), Brent, gold, the US 10-year yield and the VIX, with the 1-day and 1-week change. Moves larger than 2.5 times that market's typical move over six months are flagged, and the three biggest weekly moves are named in one line.
- Add a stock by company name: the menu searches Yahoo Finance, lists matches with Nordic exchanges first, and adds the one you pick with its name. An exact ticker is added directly.
- "At a glance" table at the top of the watchlist: every stock's last close, 1-week and 6-month change, best week first, each linking to its section. Stocks without price data are named below it.
- "The week in two minutes" at the top of the report: index moves, how many watchlist stocks rose and the average move, best and worst week, how many beat OMXS30, and the six-month leader and laggard.
- Price context for each stock: how far the price is below its 52-week high (and whether it is near the top or bottom of the range), and a note when this week's trading volume was unusually high or low.
- Insider purchases and short interest from Finansinspektionen's free registers. Each stock shows the share purchases its insiders made public in the last 14 days, with a **Cluster buy** note when two or more different insiders bought (also named in "The week in two minutes"), and its short interest with the change on last week's report. Both registers are fetched once per run; last week's short interest is kept in `short_interest.json` next to the seen-news file. `scripts/smoke_fi_registers.py` checks both against live data.
- Five new metrics for each stock, chosen for their research record: EV/EBIT, gross profit to assets, return on invested capital (ROIC), operating margin with its change on the year before, and 12-month momentum skipping the last month. They come from yfinance's annual statements and a 13-month price history, are explained in the [metrics glossary](docs/metrics-glossary.md), and are passed to the AI outlook. `scripts/smoke_fundamentals.py` checks them against live data.
- Two risk measures for each stock over the last 6 months: volatility (as a yearly rate) and the largest fall from a high.
- "Coming up" section above the watchlist: results days and ex-dividend days in the next 14 days.
- Docs: a plain-language [metrics glossary](docs/metrics-glossary.md) and an [architecture overview](docs/architecture.md).
- AI forecasts for an identical prompt are reused for 24 hours (`output/llm_cache.json`), so generating a report again when prices haven't changed, such as at the weekend, doesn't spend free-tier quota. `WEEKLY_CLOSE_NO_LLM_CACHE=1` turns it off.
- News items that no earlier report showed are listed first and marked **New**. The memory is a small JSON file (`output/seen_news.json`, or `WEEKLY_CLOSE_STATE_PATH`) so a scheduled cloud run can carry it between runs.
- Email delivery: `python -m weekly_close.email_delivery` sends the newest report through Gmail SMTP (app password from environment variables), with the Markdown file and charts attached; `--dry-run` writes an `.eml` file instead.
- HTML version of the report for desktop reading (`python -m weekly_close.report.html`): overview sections in two columns, one card per stock, gains in blue and losses in orange.
- Beginner mode, `weekly-close report --beginner` (or `WEEKLY_CLOSE_AUDIENCE=beginner`): the same data, rendered for someone who has never invested. Each stock gets a *What this means* list that puts its numbers in plain words with its own figures ("You pay 24.3 kr for every 1 kr the company earned over the last year"), risk first. The HTML page adds an "i" next to every term that opens its definition (no script) and a switch to hide the notes; both outputs end with *Words in this report*, each term explained once. The lines come from fixed rules, not the language model, so they are predictable and tested.
- The metrics glossary is now data, `src/weekly_close/report/glossary.toml`, with a plain-language definition per term; `docs/metrics-glossary.md` is generated from it (`python -m weekly_close.report.glossary`) and gains volatility and the largest fall from a high.

### Changed

- The email is now a short, phone-friendly HTML teaser with a plain-text version: the two-minute summary, the at-a-glance table and the next few "Coming up" dates, with a **Read the full edition** link to the week's page when `WEEKLY_CLOSE_WEB_URL` (or `--web-url`) names the web edition. Without an address it attaches the Markdown report and charts, as before. One column, 16 px text, colours inline and safe under dark mode, signs kept next to the colours, no images.
- Every report is also saved as data, `output/weekly_close_<date>_<time>.json`, and the Markdown and HTML are rendered from it with Jinja2 templates. The Markdown reads exactly as before. Each run now writes the HTML page too; `python -m weekly_close.report.html` rebuilds it from the `.json` (reports from before this change can't be rebuilt). In the HTML page, "Coming up" sits with the overview instead of among the stock cards, and colours come from the numbers rather than from matching text.
- The AI section is called **AI outlook** everywhere (it was "AI forecast"): the report heading, the menu, and the command flag `--outlook` / `--no-outlook` (`--no-forecast` still works). The report run is `generate_weekly_report`.
- The 52-week range shows the currency on both ends ("8.00 SEK – 16.00 SEK").
- Warnings use Python's `logging` and go to stderr, and every report run ends with a one-line summary: how many stocks worked or failed, which had no price data, which overview sections failed, and where each AI outlook came from (model, cache or rule-based fallback).
- The Gemini key is read when it is needed instead of when the program starts.
- The AI forecast is requested as structured JSON: Gemini gets a JSON schema with the four fields (Summary, Strengths, Risks, Outlook) and a real system instruction, on the `v1beta` endpoint. The free-text fallback that searched the answer for a "Risks:" paragraph is gone; an answer that still doesn't match the schema is logged and replaced by the rule-based forecast, and is never cached.
- Faster reports: each stock's Yahoo company data (`.info`) is fetched once per run instead of up to four times, and up to four stocks are fetched at the same time. Sections still appear in watchlist order, and one failing stock still affects only its own section.
- Reports are faster when Yahoo's news feed is down or empty: one request per stock instead of two, and none for the rest of the run once Yahoo reports the service as down (6 stocks: 12.3 s to 7.9 s).
- Report files are named `output/weekly_close_<date>_<time>.md` (was `daily_report_...`), and the menu says "Generate report": the product is a weekly briefing. Older reports are still found for Q&A.
- Each price history is downloaded once per run (reused for 15 minutes), so report sections that need the same stock share one download and show identical numbers while markets are open.
- Price charts use blue for gains and orange for losses (readable with red-green colour blindness), state the change in the title, and mark the latest close.
- The Cision search keeps only releases published by the company itself; it used to mix in releases from other companies that mention the name.
- More report titles are recognised as financial reports (e.g. "Interim report", "Nine-month report", "the third quarter").
- The AI forecast reuses the press releases fetched for the report instead of downloading them a second time, and sees their headlines.
- The watchlist is a plain-text file, `watchlist.txt`, instead of a database table. An existing watchlist is moved to the file automatically the first time it is used.
- The report title names the week ("The Weekly Close: week 49, 2026") and the date the prices are from ("Prices as of Friday 4 December 2026"), instead of a generation timestamp.
- CI installs the exact versions pinned in `uv.lock` (it used to resolve the newest versions with pip), fails when the lock file is out of date, and runs on Windows as well as Linux.

### Removed

- `format_percentage`, an unused helper that guessed whether a number was a fraction or a percent (0.5% would have printed as 50%).
- The unused plain-text `build_stock_section`, which also downloaded 5 years of price history it never used.

### Fixed

- Reports no longer stall without a sign of life: each stage prints a progress line ("World markets...", "Stock sections..."), each stock logs when it is done, and every stage and stock has a time limit (3 minutes per stage, 5 per stock). One that runs over is skipped and named in the run summary, and the rest of the report is built.
- Swedish rates and the FI registers failed on some Windows machines with `CERTIFICATE_VERIFY_FAILED`: HTTPS certificates are now checked with the operating system's trust store (the `truststore` package), as a browser does.
- The AI forecast prompt stated performance, yields and ownership as raw fractions ("0.0035") and amounts without units, which the model could misread by a factor of 100. Every number now carries its unit: "+0.35%", "52.2 billion SEK", "unavailable" for missing values.
- Dividend yield was shown 100 times too high (e.g. 31.00% instead of 0.31%): yfinance reports it as a percent number, unlike the other ratios. It is now converted to a fraction when fetched.
- A stock that fails to load no longer stops the whole report: it gets a short note and the other stocks are still reported. The same applies to the index summary.
- The Company section no longer shows "N/A · N/A · N/A" for stocks without a profile.
- The Earnings calendar section was always missing: current yfinance returns the calendar as a dict, which was dropped. It now shows the next report date with the EPS estimate and range, and an upcoming ex-dividend date.
- Saved reports saved within the same second are now returned newest first; before, the "latest" report could be the older one.

### Security

- The Gemini API key is sent in the `x-goog-api-key` header instead of the URL, so it cannot end up in logged URLs or error messages.

## [0.1.0] - 2026-12-02

First public release: an on-demand Markdown report for a watchlist of stocks.

### Added

- Interactive command-line menu (`weekly-close`): manage the watchlist, generate a report, ask questions about it.
- Watchlist and saved reports in a local SQLite database.
- Market overview for OMXS30 and the S&P 500 (today, 1 week, 6 months) with charts.
- Per-stock section: performance, key metrics in the stock's own currency, company profile, ownership, analyst rating counts, insider activity, earnings dates and a compact price chart.
- Cision press-release miner: finds a company's releases via RSS, detects financial reports (English and Swedish titles) and extracts the text from the page or PDF.
- AI forecast per stock (Gemini free tier) returned as structured JSON: summary, strengths, risks, outlook.
- Rule-based fallback forecast when no API key is set or Gemini is unavailable, slow or overloaded, so the report always completes.
- Q&A about the latest report.
- Unit tests and a GitHub Actions workflow (tests, entry-point check, package build).
