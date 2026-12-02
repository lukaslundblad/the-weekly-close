# StrattonOakbot Data Schema

## Overview

The Cision news miner (`src/strattonoakbot/news/cision.py`) returns a list of announcement dictionaries. Each dictionary contains metadata and extracted content from a press release or news item.

## Item structure

Each item returned by `fetch_company_press_releases(company_name, ticker=None, max_items=10, timeout=8)` is a dictionary with the following fields:

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `title` | str | Yes | Announcement headline / press release title |
| `link` | str | Yes | URL to the original Cision press release page |
| `pubDate` | str | Yes | ISO 8601 publication timestamp (e.g., `2026-07-03T13:43:08+00:00`) |
| `description` | str | No | RSS/Atom feed summary or snippet (may be None) |
| `type` | str | Yes | Classification: `FinancialReport` or `News` |
| `content` | str | No | Extracted text from the linked announcement or PDF (may be None if extraction fails) |

## Type field values

- `FinancialReport` — detected by a mix of English and legacy Swedish keywords (examples: delårsrapport, bokslutskommuniké, resultat, Q1–Q4, earnings, results). Swedish tokens are kept for backward compatibility in title detection.
- `News` — any other announcement type

## Content extraction

The `content` field is populated only when:

1. The miner successfully fetches the linked page or PDF.
2. The extraction heuristic finds parseable content.

If extraction fails or the target is unreachable, `content` is `None`.

### HTML extraction
- For regular Cision press release pages, the miner:
  - searches for `<article>` tags
  - falls back to common container IDs/classes (article, content, main, pressrelease)
  - strips HTML tags and collapses whitespace
  - caps the extracted text at 3000 characters

### PDF extraction
- For direct PDF URLs, the miner:
  - uses `pdfminer.six` (if installed) to extract text
  - caps the extracted text at 5000 characters
  - returns `None` if `pdfminer.six` is not available

## Example item

```json
{
  "title": "Volvo Cars reports Q2 2026 sales",
  "link": "https://news.cision.com/volvo-car-ab--publ-/r/volvo-cars-reports-q2-2026-sales,c4370183",
  "pubDate": "2026-07-02T07:00:00+00:00",
  "description": "Volvo Cars reported global sales of 171,501 cars in the second quarter of 2026...",
  "type": "FinancialReport",
  "content": "Volvo Cars reports Q2 2026 sales Thu, Jul 02, 2026 09:00 CET Report this content Volvo Cars reported global sales of 171,501 cars in the second quarter of 2026, down 5.6 per cent from the same period last year. This reflects the continued challenging operating environment across regions, especially in China... [truncated at 3000 chars]"
}
```

## Deduplication

Within a single run, the miner removes duplicates by `(link, pubDate)` tuple. If two items share the same link and publication date, only the first occurrence is retained.

**Note:** Cross-run deduplication (across multiple invocations) requires database persistence, which is on the backlog.

## Extraction errors

If extraction fails silently (network timeout, parse error, missing `pdfminer.six`), the item is still returned but without a `content` field (or with `content: None`).

## Using the data

Example Python usage:

```python
from strattonoakbot.news.cision import fetch_company_press_releases

items = fetch_company_press_releases("Volvo", ticker="VOLV", max_items=10, timeout=10)

for item in items:
    if item.get('type') == 'FinancialReport':
        print(f"Title: {item['title']}")
        print(f"Date: {item['pubDate']}")
        if item.get('content'):
            print(f"Content preview: {item['content'][:200]}...")
        else:
            print(f"Link: {item['link']} (content not extracted)")
```

## Future enhancements

- Structured field extraction (e.g., report date, event time, key metrics)
- Cross-run persistence to avoid duplicate processing
- PDF direct link detection and extraction
- Extended source support (Nasdaq Stockholm, SEC/EDGAR, local registries)
