# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- Report files are named `output/weekly_close_<date>_<time>.md` (was `daily_report_...`), and the menu says "Generate report": the product is a weekly briefing. Older reports are still found for Q&A.

### Removed

- The unused plain-text `build_stock_section`, which also downloaded 5 years of price history it never used.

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
