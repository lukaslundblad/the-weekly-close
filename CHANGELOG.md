# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Web edition stock cards: every stock leads with its name and ticker, last close and changes, a six-month trend line, one **What changed** line, the scorecard as dots (with arrows when a score moved) and this week's signals; the full details are one click away. Reports now keep the company's name.
- Scorecard for every stock: Value, Quality, Momentum, Sentiment and Risk, each 1 to 5 by rank within the watchlist, with "up from 3" when it moved since the last stored week. A **Signals this week** section near the top lists this week's events per stock (insider purchases and cluster buys, short interest moves, unusually large weekly moves, new 52-week highs or lows, financial reports), or says that nothing stood out.
- Weekly history of the numbers: each run stores every stock's close, metrics, short interest and insider buyers in `history/YYYY-WW.json` next to the seen-news file, and each stock gets a **What changed since week N** list (P/E or EV/EBIT moved 10% or more, margins and ROIC by a percentage point or more, momentum turning, insider buying starting). The Sunday workflow now keeps this state, the seen news and the short interest between runs, so its edition marks news correctly too.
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

### Changed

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
