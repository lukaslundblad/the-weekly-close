# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- News items that no earlier report showed are listed first and marked **New**. The memory is a small JSON file (`output/seen_news.json`, or `WEEKLY_CLOSE_STATE_PATH`) so a scheduled cloud run can carry it between runs.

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
