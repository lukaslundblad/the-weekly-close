# News miner (Cision press releases)

`src/weekly_close/news/cision.py` finds a company's own press releases through Cision's public RSS search, classifies them, and extracts their full text so the LLM can read them. It uses only the standard library (`urllib`, `xml.etree`), plus `pdfminer.six` for PDFs when installed (`uv sync --extra pdf`).

## Main entry point

```python
from weekly_close.news.cision import company_search_name, fetch_company_press_releases

name = company_search_name("Volvo Car AB (publ.)")   # -> "Volvo Car AB"
items = fetch_company_press_releases(name, ticker="VOLCAR-B.ST", max_items=10, timeout=8)
for item in items:
    print(f"[{item['type']}] {item['pubDate']} {item['title']}")
```

`fetch_company_press_releases(company_name, ticker=None, max_items=10, timeout=8, fetch_content=True)` searches Cision for the company name, keeps only the company's own releases (see *Issuer filter* below), removes duplicates, sorts newest first, classifies each item and, with `fetch_content`, extracts its text. Search by **company name**: ticker symbols such as `BRAV.ST` never match, so the ticker is only a last-resort search term. `company_search_name` turns a yfinance name into a search term by dropping "(publ)" and share-class suffixes. The function returns an empty list when nothing is found or every request fails; it does not raise.

The report calls it with `fetch_content=False` unless the AI outlook is on, since extracting text costs one or more requests per release.

## Item fields

| Field | Type | Description |
|-------|------|-------------|
| `title` | str | Headline |
| `link` | str | URL of the press release on Cision |
| `pubDate` | str | ISO 8601 publication time, e.g. `2026-07-02T07:00:00+00:00` |
| `description` | str or None | RSS summary, when available |
| `type` | str | `FinancialReport` or `News` |
| `content` | str or None | Extracted text from the page or PDF; `None` if extraction failed |

Example:

```json
{
  "title": "Volvo Cars reports Q2 2026 sales",
  "link": "https://news.cision.com/volvo-car-ab--publ-/r/volvo-cars-reports-q2-2026-sales,c4370183",
  "pubDate": "2026-07-02T07:00:00+00:00",
  "description": "Volvo Cars reported global sales of 171,501 cars in the second quarter of 2026...",
  "type": "FinancialReport",
  "content": "Volvo Cars reported global sales of 171,501 cars in the second quarter of 2026, down 5.6 per cent..."
}
```

## How it works

**Search.** Cision's public RSS search, `https://news.cision.com/rss/search/?q=<name>`, returns about 24 recent releases that mention the name. Other URL shapes (`/search?format=rss`, `/<name>/rss`) return 404, and `/rss/<company-slug>` returns the global feed whatever the slug.

**Issuer filter** (`filter_by_issuer`). Every release URL names its issuer: `news.cision.com/<issuer>/r/...`. The search results are grouped by issuer, and the issuer whose slug best matches the company name is kept (Jaccard similarity of the distinctive words, ignoring legal forms such as *AB*, *publ*, *ASA*; ties go to the issuer with more releases). So "AB Volvo" keeps `ab-volvo` and drops `volvo-trucks` and `volvo-car-ab--publ-`. When no issuer shares a word with the name (the company does not publish on Cision, e.g. Pandora), the result is empty rather than other companies' news.

**Classification.** A title counts as a `FinancialReport` when it contains report keywords in English (*earnings*, *results*, *interim report*, *month report*, *quarter*, *Q1*–*Q4* as a word, ...) or Swedish (*delårsrapport*, *bokslutskommuniké*, *årsredovisning*, ...). The keywords are in `ENGLISH_REPORT_KEYWORDS` and `SWEDISH_REPORT_KEYWORDS`; the Swedish ones match Swedish-language source titles.

**Deduplication.** Within one run, items with the same `(link, pubDate)` are dropped, keeping the first. Across runs, `seen_news.py` remembers the releases a report showed, so the next report marks the others **New**.

**Buyback notices** (`news/buybacks.py`). Companies buying back shares publish a near-identical notice every week. Those from the last 30 days become one item, "Share buybacks: 255,000 shares for 38.1M SEK in total (5 notices since 23 November)", linking to the newest. The numbers are read from each notice's text; if one can't be read, the line gives the number of notices without a total. News about the programme itself (started, completed) stays separate.

**HTML extraction** (`fetch_article_text(url, timeout=8, max_chars=3000)`): removes scripts and styles, looks for `<article>`, then common content containers (`article`, `content`, `main`, `pressrelease`), strips tags and collapses whitespace. Capped at 3,000 characters.

**PDF extraction** (`fetch_pdf_text(url, timeout=20, max_chars=5000)`): a URL is treated as a PDF if its suffix says so, its HTTP headers say so, or its first bytes are `%PDF`. Text is extracted with `pdfminer.six`, capped at 5,000 characters; returns `None` if `pdfminer.six` is not installed.

**Errors.** Network errors, timeouts and parse failures are caught: items are still returned, with `content` set to `None`.

## Manual checks

These scripts call the live services:

```powershell
uv run python scripts/smoke_news_miner.py            # counts and extraction per company
uv run python scripts/smoke_financial_reports.py     # financial-report detection
uv run python scripts/smoke_extraction_snippets.py   # prints extracted text snippets
```

## Companies not on Cision (Yahoo)

When Cision has nothing from the last 180 days for a company (some left it years ago, and the search still finds their old releases), `news/yahoo_press.py` reads Yahoo Finance's press release list for the ticker. It carries GlobeNewswire, PR Newswire and others, but also releases that only mention the stock. A release is kept when the company is named in the title, or in the first 200 characters of the text and it isn't market research. A third party's release with the company in its title (a credit rating, a partner's news) still gets through. Links go to Yahoo's copy.

Checked live on 2026-12-22: BTS Group and Pandora are covered. Swedencare and Protector Forsikring are not, and are read from their own pages (below). Nasdaq Nordic's [RSS feeds](https://subscribe.news.eu.nasdaq.com/rss) don't help: they hold the exchange's own news and trading notices, not company releases.

## Companies read from their own pages

`news/company_pages.py` reads the investor pages of the companies in `COMPANY_PAGES`, when Cision has nothing recent and before Yahoo is asked. It takes each release's date, title and link, and looks for no class names, only a date followed by a title and a link into the release folder.

- **Swedencare:** the full list is drawn by a script, so the front page (the newest release) and the financials page (all reports) are read. When two other releases come out in the same week, only the newest is seen.
- **Protector Forsikring:** the page lists the last 100. Notices of insider trades and of bond interest are left out, since there are several a week.

To add a company, check its robots.txt and any terms first, then add an entry and try it live. A page where nothing is found logs a warning, because a redesign is the likely cause.

The exchanges' services are not used: [NewsWeb](https://newsweb.oslobors.no/disclaimer)'s copyright notice allows private use only, and [Nasdaq's terms](https://www.nasdaq.com/legal) forbid automated capture.

## Coverage and a second source (MFN)

Many Swedish issuers publish through MFN (Modular Finance) rather than Cision, so some watchlist companies get no press releases in the report. To see which, run:

```powershell
uv run python scripts/smoke_press_coverage.py      # every stock in watchlist.txt
```

It prints, per stock, the name searched, how many releases Cision returned and the newest date, and lists the companies with none (or only old ones) to check on mfn.se.

What MFN offers, from its integration guide (checked 2026-12-07):

- A JSON (or XML) feed at `https://feed.mfn.se/v1/feed/<feed_id>`, filterable by `type` (`ir`/`pr`), `tag` (for example `sub:report:interim`, `:regulatory`), `lang`, `from`/`to` dates, with up to 500 items per request ([feed docs](https://modfin.gitbook.io/mfn-integration-guide/-MbDBLBpI3LuyvwyWLVw/api/feed)).
- The `feed_id` is handed out by MFN when an integration is set up, typically for an issuer's own IR website. The guide says nothing about access for third parties, price or terms.

**Recommendation:** run the coverage script first. If several watchlist companies are missing, ask MFN (contact details on mfn.se) whether a free, non-commercial feed for personal use is possible before building anything; adding MFN is a new data source, so it needs a go-ahead under the project rules. Scraping mfn.se's web pages instead would be fragile and may break its terms, so it is not proposed.
