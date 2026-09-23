# StrattonOakbot

A Swedish-focused news and financial report miner built around Cision RSS and press release extraction.

## What this project does

- Searches Cision RSS for company press releases using company names and optional tickers.
- Detects financial report announcements such as quarterly earnings, interim reports, and other investor-related releases.
- Extracts the actual linked content from Cision press release pages.
- Optionally extracts text from PDFs when a direct PDF link is detected and `pdfminer.six` is installed.

## Current capabilities

- `news/news_miner.py` is the core module.
- It can fetch RSS/Atom from Cision search endpoints.
- It deduplicates items within a run by `link` and `pubDate`.
- It classifies announcements as `FinancialReport` or `News`.
- It extracts body content from HTML press release pages.
- It performs robust PDF detection using suffix checks, HTTP `HEAD`, and partial ranged downloads.

## Data available now

For each discovered Cision item, the miner returns a dictionary containing:

- `title` — announcement headline
- `link` — URL to the original Cision press release
- `pubDate` — normalized publication timestamp
- `description` — RSS/Atom summary (when available)
- `type` — classification such as `FinancialReport` or `News`
- `content` — extracted text from the linked announcement page or PDF

### Example data you can now get

- Earnings and sales announcements such as "Volvo Cars reports Q2 2026 sales"
- Webcast and analyst briefing invitations for report releases
- Quarterly and interim report notices from Swedish issuers
- Full press release body text from Cision pages

## How to run

From the project root:

```powershell
python scripts\debug_financial_extraction.py
```

This script runs the miner for sample companies and prints actual extracted content snippets.

Developer note: This repository is maintained by a single developer. Automated edits by agents (including this assistant) will only apply patches and run tests; commits, branch creation, or push operations will not be performed unless you explicitly instruct me to "please commit" or give equivalent permission.

### Optional PDF support

If you install the `pdf` extra, the miner will attempt to parse PDF text for direct PDF links.

```powershell
python -m pip install .[pdf]
```

## Key files

- `news/news_miner.py` — Cision RSS fetcher, financial report detection, content extraction, and PDF support.
- `scripts/debug_financial_extraction.py` — debug helper that prints real extraction results for sample companies.
- `scripts/test_financial_reports.py` — validation tests for financial report detection and extraction.
- `pyproject.toml` — project metadata and optional `pdfminer.six` dependency.

## Project status

Last updated: 2026-09-23

The current system is working for Swedish Cision-based financial report discovery and extraction. Recent maintenance updates include:

- Fixed truncated or missing report sections in `reports/report_generator.py` (ensures analyst notes and ownership display correctly).
- Improved ownership parsing in `news/news_fetcher.py` so `Major holders` prints readable values when available.
- Added `CONTRIBUTING.md` with developer and AI-agent guidelines.
- Ran unit tests after fixes: 11 tests passed.

The system remains ready to use as a data source for alerts, summaries, and research on Swedish issuers.

## Next steps

- Add cross-run persistence for seen links and announcements (DB-backed state to avoid duplicate analysis across runs).
- Add Nasdaq Stockholm announcement scraping and parsing.
- Add corporate action parsing (dividends, buybacks, splits).
- Add additional filings sources such as SEC/EDGAR and other exchange/registry feeds.
- Begin English-ification of reports and code (project is currently Swedish-focused; see `PROJECT_PLAN.md` for migration checklist).
