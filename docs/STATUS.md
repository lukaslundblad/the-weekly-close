# Project status

*Last updated: 2026-12-02*

**In one line:** a weekly market briefing for my watchlist. Free to run, clean to read, useful in 2 minutes or in 15.

## Now

- `fix/report-formatting`: correct currencies, readable numbers, compact charts, no broken or empty sections, Q&A reuses the latest report.
- Then: release v0.1.0, make the repo public and protect `main` on GitHub.

## Next (proposed order, one branch each)

| # | Branch | What it delivers |
|---|--------|------------------|
| 1 | `feat/report-news` | Show news in the report. Yahoo's news feed is currently down, so use Cision press releases (searched by company name; today they are searched by ticker, which likely finds nothing) |
| 2 | `refactor/llm-provider-setting` | `LLM_PROVIDER=gemini\|none` setting with a small adapter interface; one automatic retry when Gemini is busy |
| 3 | `feat/watchlist-file-search` | Watchlist in a file; add a stock by company name instead of exact ticker |
| 4 | `feat/world-status` | World/macro section at the top; big overnight moves flagged |
| 5 | `feat/html-report` | Newspaper-style HTML report: TL;DR at the top, two columns, colour, small charts, compact stock cards. Mockup first for owner feedback |
| 6 | `feat/seen-news-state` | Memory of previous reports so each report focuses on what's new and doesn't repeat itself. Must also work for the scheduled cloud run (e.g. a small history file kept in the repo), not only the local `bot_data.db` |
| 7 | `feat/weekly-publish` | Sunday ~07:30 scheduled run, published to GitHub Pages |
| 8 | `feat/email-delivery` | Email the report (Gmail SMTP, free) |

## Done

- 2026-12-02: Structured JSON AI forecast with a free fallback when Gemini is down (503) or no key is set.
- 2026-12-02: Public-repo cleanup: README rewrite, MIT license, local data and debug outputs untracked; `bot_data.db` removed from git history.
- 2026-12-02: Project docs: status overview (this page), contribution conventions, agent context file.
- 2026-12-02: One CI workflow on every PR and push to `main` (manual runs possible).
- 2026-12-02: Report no longer crashes when Gemini times out; it falls back per stock.
- Earlier: CLI, watchlist, Markdown report with charts, Cision press-release miner, Gemini integration, CI.

## Parked (not now)

- US filings (SEC/EDGAR), Avanza support, Nasdaq Stockholm fetcher (half-built), Q&A beyond the CLI.
- Corporate actions (dividends, buybacks, splits), deeper first-time analysis of newly added stocks, sector peer comparison.

## Revisit later

- **Public watchlist:** the watchlist will be visible in the public repo. Fine for now; could move to a private GitHub variable.
- **Scheduled workflow inactivity:** GitHub can pause scheduled workflows in repos without recent activity; check how the weekly job keeps itself alive.

## Decisions log

| Date | Decision |
|------|----------|
| 2026-12-02 | Everything must be free. LLM default stays Gemini free tier. |
| 2026-12-02 | English only for code, comments, docs and reports. |
| 2026-12-02 | Weekly cadence, ready Sunday ~07:30 Stockholm time; delivered via GitHub Pages + email. |
| 2026-12-02 | Report gives takeaways and things to watch, not buy/sell recommendations. |
| 2026-12-02 | Watchlist may be public for now. |
| 2026-12-02 | `main` is protected: merges need the owner's OK. Branches/PRs otherwise move freely. |
| 2026-12-02 | Presented as a personal project; commits authored by the owner. |
