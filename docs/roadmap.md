# Roadmap

*Last updated: 2026-12-04*

**Goal:** a weekly market briefing for a personal watchlist. Free to run, clean to read, useful in 2 minutes or in 15.

Each item is one branch and one pull request. Released changes are listed in the [changelog](../CHANGELOG.md); the reasoning behind choices is in [decisions](decisions.md).

## Now

- **v0.1.0** released on 2026-12-02 (on-demand Markdown report). Next up: item 1 below.

## Next

| # | Branch | What it delivers |
|---|--------|------------------|
| 1 | `feat/report-news` | **In review.** News in the report. Yahoo's news feed is unreliable, so use Cision press releases, searched by company name (today the report searches by ticker, which finds little) |
| 2 | `refactor/llm-provider-setting` | `LLM_PROVIDER=gemini\|none` setting behind a small adapter interface; one automatic retry when Gemini is busy |
| 1 | `feat/report-news` | News in the report. Yahoo's news feed is unreliable, so use Cision press releases, searched by company name (today the report searches by ticker, which finds little) |
| 2 | `refactor/llm-provider-setting` | **In review.** `LLM_PROVIDER=gemini\|none` setting behind a small adapter interface; one automatic retry when Gemini is busy |
| 3 | `feat/watchlist-file-search` | Watchlist in a file; add a stock by company name instead of its exact ticker |
| 4 | `feat/world-status` | **In review.** World-markets section at the top; large overnight moves flagged |
| 3 | `feat/watchlist-file-search` | **In review.** Watchlist in a file; add a stock by company name instead of its exact ticker |
| 4 | `feat/world-status` | World-markets section at the top; large overnight moves flagged |
| 5 | `feat/html-report` | Newspaper-style HTML report for desktop reading: TL;DR at the top, two columns, colour, small charts, compact stock cards. Design mockups first |
| 6 | `feat/seen-news-state` | Memory of previous reports, so each report focuses on what's new. Must also work for the scheduled cloud run, not only the local database. *In review:* JSON state file, used for the news list; press releases (`feat/report-news`) use it once both are merged |
| 5 | `feat/html-report` | Newspaper-style HTML report for desktop reading: TL;DR at the top, two columns, colour, small charts, compact stock cards. Design mockups first. *In review:* first step, the Markdown report converted and laid out as overview sections plus one card per stock |
| 6 | `feat/seen-news-state` | Memory of previous reports, so each report focuses on what's new. Must also work for the scheduled cloud run, not only the local database |
| 7 | `feat/weekly-publish` | Scheduled run every Sunday ~07:30 (Stockholm), published to GitHub Pages |
| 8 | `feat/email-delivery` | Email the report (Gmail SMTP). *In review:* plain-text email with the Markdown file and charts attached; an HTML body follows `feat/html-report` |

Target for **v0.2.0**: items 1–8, i.e. the weekly briefing delivered by web page and email.

## Later / parked

- US filings (SEC/EDGAR), Avanza support, finishing the Nasdaq Stockholm fetcher, Q&A beyond the CLI.
- Corporate actions (dividends, buybacks, splits), deeper first-time analysis of newly added stocks, sector peer comparison.
- Phone-friendly report layout.

## Open questions

- **Public watchlist:** the scheduled run needs the watchlist in the repository, which makes it public. Acceptable for now; could move to a private GitHub variable.
- **Scheduled workflow inactivity:** GitHub can pause scheduled workflows in repositories without recent activity; decide how the weekly job keeps itself alive.
