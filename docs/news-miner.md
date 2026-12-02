# News miner (Cision press releases)

`src/strattonoakbot/news/cision.py` finds a company's own press releases through Cision's public RSS search, classifies them, and extracts their full text so the LLM can read them. It uses only the standard library (`urllib`, `xml.etree`), plus `pdfminer.six` for PDFs when installed (`uv sync --extra pdf`).

## Main entry point

```python
from strattonoakbot.news.cision import fetch_company_press_releases

items = fetch_company_press_releases("Volvo Cars", ticker="VOLCAR", max_items=10, timeout=8)
for item in items:
    print(f"[{item['type']}] {item['pubDate']} {item['title']}")
```

`fetch_company_press_releases(company_name, ticker=None, max_items=10, timeout=8)` searches Cision for the company name (and the ticker as a fallback search term), removes duplicates, classifies each item and extracts its content. Search by **company name**: ticker symbols such as `BRAV.ST` rarely match. It returns an empty list when nothing is found or every request fails; it does not raise.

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

**Classification.** A title counts as a `FinancialReport` when it contains report keywords in English (*earnings*, *results*, *Q1*–*Q4*, ...) or Swedish (*delårsrapport*, *bokslutskommuniké*, *årsredovisning*, ...). The Swedish keywords match Swedish-language source titles and are kept in a clearly named constant.

**Deduplication.** Within one run, items with the same `(link, pubDate)` are dropped, keeping the first. Remembering items across runs is on the [roadmap](roadmap.md).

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
