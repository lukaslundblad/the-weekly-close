# StrattonOakbot Project Plan

## Project Overview
- Project name: StrattonOakbot
- Goal: Create a daily AI-generated financial newspaper for a user’s watchlist of stocks.
- The system should generate a short report (roughly two pages, depending on how many stocks are followed) that explains what has happened recently in the market and what matters for the user’s watched companies.
- The report should be built around a watchlist of stocks that the user cares about, and it should focus on the information that actually moves stock prices rather than overwhelming the user with noise.

## Core Vision
- The bot should begin with how the watched stocks have moved over:
  - today
  - 1 week
  - 6 months
- It should also include how major indexes (Swedish and US) have moved over the same time periods.
- Charts are preferred for both stock price movement and index movement.
- For each watched stock, the report should include:
  - recent news and company events since the last report
  - earnings reports and quarterly updates
  - analyst expectations and expert views
  - insider trading activity
  - institutional ownership changes and major holder changes
  - sector peer comparison
  - a longer-term chart (5 years) and a shorter trend chart (1 month)
  - an optional AI-generated outlook section that can be turned on or off

## Key Requirements
- The user has a watchlist of stocks they are interested in.
- All relevant articles and information should be stored in a database so the AI can build on previous context.
- The system should avoid repeating old news and should continue from where it left off in the previous run.
- If a new stock is added, the system should perform a deeper initial analysis of the company and its longer-term history.
- The user should be able to ask follow-up questions to the AI about a stock or article.
- The system should work for stocks available on Avanza.
- The bot should filter out noise and focus on the highest-signal information for a beginner investor.

## Current Status
- Last updated: 2026-09-23
- Overall status: The Swedish Cision press release miner is implemented and validated, including financial report detection and content extraction.
- Recent maintenance updates (2026-09-23):
  - Fixed truncated and missing report sections in `reports/report_generator.py` so Analyst Notes and Ownership display correctly.
  - Improved `fetch_basic_ownership_info` in `news/news_fetcher.py` to format `major_holders` when available.
  - Added `CONTRIBUTING.md` with AI and human contributor guidelines.
  - Ran unit tests after changes: 11 tests passed.
  - Added TODO entries for English-ification and macro/competitor report items.

## Completed Items
- [x] Create the initial repository structure
- [x] Add core package/module layout
- [x] Add initial test files
- [x] Create this project planning document
- [x] Implement a basic report generation flow
- [x] Add basic watchlist support
- [x] Add basic database support for reports and report files
- [x] Implement Cision RSS press release discovery in `news/news_miner.py`
- [x] Add financial report classification and extraction support
- [x] Add runtime deduplication by `link`/`pubDate`
- [x] Add robust PDF URL detection and optional PDF text extraction
- [x] Run end-to-end miner smoke tests for sample companies
- [x] Update README and project plan documentation

## Backlog
- [ ] DB-backed persistence of seen links (cross-run continuation)
- [ ] Add Nasdaq Stockholm announcement scraping and parsing
- [ ] Add corporate action extraction (dividends, buybacks, splits)
- [ ] Add regulatory and local filings sources (Bolagsverket, other Swedish sources)
- [ ] Add SEC / US filings support (EDGAR, 8-K, Form 4, earnings filings)
- [ ] Improve structured extraction of key fields from press releases
- [ ] Add cross-source correlation between Cision, exchange announcements, and company IR
- [ ] Add alerting/summarization workflows for investors
- [ ] Add follow-up Q&A and continuation support for user queries
- [ ] Add tests for persistence, continuation, and long-term state
- [ ] Improve extraction robustness and coverage for more issuers

## Implementation Notes
- The current report generator already includes sections for:
  - index summary
  - stock performance
  - metrics
  - recent news
  - ownership summary
  - optional AI forecast
- The next step is to make these sections more complete and connect them to historical context stored in the database.
- A simple starting point for state tracking would be:
  - last generated report date
  - last seen news/article IDs or hashes
  - last summary/context snapshot per ticker

## Next Steps
1. Define the report state model in the database.
2. Implement DB-backed persistence of seen Cision links and announcements.
3. Add Nasdaq Stockholm announcement scraping and parsing support.
4. Add corporate action extraction and regulatory filing sources.
5. Improve structured extraction so the system can capture key data fields from press releases.
6. Add alerting/summarization workflows and follow-up Q&A support.

## Roadmap & Milestones

High-level milestones and rough ETAs:
- M1: Stabilize core data pipelines (fetchers, miner, parsers)
  - Tasks: harden yfinance fetches, improve error handling and retries, add unit tests for fetchers
  - ETA: ~2 weeks

- M2: Improve report generation and templates
  - Tasks: fix formatting edge cases (ownership, analyst notes), add configurable templates, add graphs and caching
  - ETA: ~2 weeks

- M3: AI Forecasting & LLM safety
  - Tasks: finalize LLM prompt templates, add rate-limiting and error handling, add user-configurable LLM toggles
  - ETA: ~3 weeks

- M4: CI/CD and contributor experience
  - Tasks: GitHub Actions for tests and linting, `CONTRIBUTING.md` and PR templates, automated release steps
  - ETA: ~1 week

Next actions (short term):
- Create GitHub issues for the milestone tasks and assign priorities.
- Open a PR with the English-ification changes and include the summary as the PR description (if desired).


## Status Log
- 2026-07-03: Updated the plan based on the original project vision: a daily watchlist-driven financial report with AI analysis, historical context, and database-backed continuation.

## News Mining Plan (Prioritized)
You have chosen to prioritize news mining first. Here is the plan based on that direction:

Goals
- Fetch a company's own press releases and regulatory releases in near-real time, primarily from Cision RSS.
- Extract full text from press releases so the LLM can read and analyze the content (not just links).
- Add high-signal sources: insider transactions, quarterly earnings reports, analyst notes, and institutional/major-holder changes.
- Persist and deduplicate later in the DB (to be implemented in the next phase); focus now on reliably fetching and cleaning the data.

Strategy
- Primary source: Cision public RSS feeds (search by company name and ticker).
- Implement a lightweight RSS/HTML extractor without heavy external packages (`urllib` + `xml.etree.ElementTree` + simple HTML cleaning).
- For each hit: fetch and heuristically clean the article HTML to plain text (trim snippets to a reasonable length for LLM prompts).
- Supplement with other data sources (SEC EDGAR for US insiders, local sources, Finnhub/Avanza) once the MVP is stable.

Prioritized short-term steps
1. Polish and test `news/news_miner.py` against a small set of Swedish companies (Volvo, Ericsson, etc.) to ensure stability and relevance.
2. Ensure `fetch_article_text()` extracts readable text from Cision links and typical IR pages.
3. Add a "Company press releases" section in the report (MVP; without DB persistence for the first iteration).
4. Implement simple de-duplication in the miner (idempotent per `link` or `pubDate`) — keep in-memory state for the run.
5. Build a pipeline to fetch insider transactions next and verify the format.

Notes about LLM and future DB
- The LLM must receive the press release text in the prompt to read/analyze it; a DB is needed later for long-term memory.
- When DB persistence is added: store press releases, key metadata, and extracted text so we can perform retrieval and avoid repetition.

Short term: focus 100% on news fetching, text extraction, and verification. Database and continuity work will be implemented in the next phase.
