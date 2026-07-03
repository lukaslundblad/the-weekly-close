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
- Last updated: 2026-07-03
- Overall status: The Swedish Cision press release miner is implemented and validated, including financial report detection and content extraction.
- Notes: The repository now contains working Cision RSS mining, runtime deduplication, HTML content extraction, optional PDF parsing, and documentation updates.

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

## Status Log
- 2026-07-03: Updated the plan based on the original project vision: a daily watchlist-driven financial report with AI analysis, historical context, and database-backed continuation.

## News Mining Plan (Prioriterat)
Du har valt att prioritera nyhetshämtning och "news mining" först. Här är planen enligt din beskrivning:

Mål
- Hämta bolagets egna pressmeddelanden och regulatoriska releaser (PM) i realtid, primärt från Cision RSS.
- Extrahera full text från pressmeddelanden så att LLM:en kan läsa och analysera innehållet (inte bara länkar).
- Lägg till högsignal-källor: insidertransaktioner, kvartalsrapporter/earnings, analyst-notes och institutions-/major-holder-ändringar.
- Spara och deduplicera senare i DB (kommer implementeras i nästa fas), men fokus nu ligger på att reliably hämta och rensa datan.

Strategi
- Primär källa: Cisions publika RSS-flöden (sök på företagsnamn och ticker).
- Implementera en lättvikts RSS-/HTML-extraktor utan externa paket (`urllib` + `xml.etree.ElementTree` + enkel HTML-rensning).
- För varje träff: hämta och heuristiskt rensa artikelns HTML till ren text (trimma snippet till rimlig längd för LLM-promptar).
- Komplettera med andra datakällor (SEC EDGAR för US insiders, eller lokala källor/Finnhub/Avanza) när MVP fungerar.

Prioriterade arbetssteg (kort sikt)
1. Finputsa och testa `news/news_miner.py` mot ett urval svenska bolag (Volvo, Ericsson, etc.) för att säkerställa stabilitet och relevans.
2. Säkerställ att `fetch_article_text()` extraherar läsbar text från Cision-länkar och vanliga IR-sidor.
3. Lägg till en "Company press releases"-sektion i rapporten (MVP; utan DB-persistens första iterationen).
4. Implementera enkel dedupering i minern (idempotent per `link` eller `pubDate`) — spara lokalt i minnet vid körning.
5. Bygg en pipeline för att hämta även insidertransaktioner (sekventiellt som nästa del), och verifiera format.

Noteringar om LLM och framtida DB
- LLM:en måste få texten i prompten för att kunna läsa/analysera pressreleaser; DB behövs senare för långsiktig minne.
- När DB-persistens läggs till: spara pressreleaser, nyckelmetadata och text så vi kan göra retrieval och undvika repetition.

Kort sikt: fokusera 100% på nyhetshämtning, text-extraktion och verifiering. Databas- och kontinuitetsarbete tar vi i nästa fas.
