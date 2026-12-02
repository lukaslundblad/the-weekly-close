# Miner API Reference

## `fetch_rss(url, timeout=10)`

Fetches and parses RSS or Atom feeds from a given URL.

**Parameters:**
- `url` (str): The feed URL.
- `timeout` (int): Request timeout in seconds. Default: 10.

**Returns:**
- List of dictionaries with keys: `title`, `link`, `pubDate`, `description`.
- Empty list if fetch or parse fails.

**Example:**
```python
from strattonoakbot.news.cision import fetch_rss

items = fetch_rss("https://news.cision.com/search?q=Volvo&format=rss")
for item in items:
    print(item['title'], item['link'])
```

---

## `fetch_company_press_releases(company_name, ticker=None, max_items=10, timeout=8)`

Main entry point. Searches Cision for company press releases, classifies items, and extracts content.

**Parameters:**
- `company_name` (str): The company name to search for (required).
- `ticker` (str, optional): Stock ticker to use as a fallback search term.
- `max_items` (int): Maximum items to return. Default: 10.
- `timeout` (int): Request timeout in seconds. Default: 8.

**Returns:**
- List of dictionaries (see [data_schema.md](data_schema.md) for field details).
- Empty list if no items found or all searches fail.

**Example:**
```python
from strattonoakbot.news.cision import fetch_company_press_releases

items = fetch_company_press_releases("Volvo", ticker="VOLV", max_items=20)
print(f"Found {len(items)} items")
for item in items:
    print(f"[{item['type']}] {item['title']}")
    if item.get('content'):
        print(f"Content length: {len(item['content'])} chars")
```

---

## `fetch_article_text(url, timeout=8, max_chars=3000)`

Fetches an HTML page and extracts the article body text using heuristic parsing.

**Parameters:**
- `url` (str): The page URL.
- `timeout` (int): Request timeout in seconds. Default: 8.
- `max_chars` (int): Maximum characters to return. Default: 3000.

**Returns:**
- Extracted text string, or `None` if extraction fails.

**Extraction strategy:**
1. Removes script and style tags.
2. Looks for `<article>` tags.
3. Falls back to common container IDs/classes (article, content, main, pressrelease).
4. Strips HTML tags and collapses whitespace.

**Example:**
```python
from strattonoakbot.news.cision import fetch_article_text

text = fetch_article_text("https://news.cision.com/volvo-car-ab--publ-/r/...")
if text:
    print(text[:500])
```

---

## `fetch_pdf_text(url, timeout=20, max_chars=5000)`

Downloads a PDF and extracts its text using `pdfminer.six`.

**Parameters:**
- `url` (str): The PDF URL.
- `timeout` (int): Request timeout in seconds. Default: 20.
- `max_chars` (int): Maximum characters to return. Default: 5000.

**Returns:**
- Extracted text string, or `None` if extraction fails or `pdfminer.six` is not installed.

**Note:** Requires `pdfminer.six` to be installed. Install with:
```bash
pip install .[pdf]
```

**Example:**
```python
from strattonoakbot.news.cision import fetch_pdf_text

text = fetch_pdf_text("https://example.com/report.pdf")
if text:
    print(f"Extracted {len(text)} characters from PDF")
```

---

## Helper functions

### `_is_pdf_url(url)`

Detects if a URL points to a PDF using robust checks.

**Detection strategy:**
1. Filename suffix check (fast).
2. HTTP HEAD request to inspect `Content-Type` and `Content-Disposition`.
3. Ranged GET (first 1KB) to check for PDF magic bytes (`%PDF`).
4. Fallback to suffix check if network checks fail.

**Returns:** `bool`

### `_is_financial_report(title)`

Checks if a title appears to be a financial report by searching for a mix of English
and legacy Swedish keywords. Swedish tokens are retained for compatibility with
older feeds and titles.

**Keywords (examples):** delårsrapport, bokslutskommuniké, årsredovisning, resultat, earnings, results, Q1–Q4, kvartalsrapport, årsbokslut.

**Returns:** `bool`

### `_classify_announcement(title)`

Classifies an announcement as `FinancialReport` or `News` based on `_is_financial_report()`.

**Returns:** `str` (either `FinancialReport` or `News`)

### `_dedupe_by_link_pubdate(items)`

Removes duplicate items within a list by `(link, pubDate)` tuple. Preserves order and prefers first occurrence.

**Returns:** List of deduplicated items.

---

## Error handling

All functions handle errors gracefully and return empty results or `None` rather than raising exceptions. Network errors, timeouts, and parse failures are caught internally.

For debugging, you can run the test scripts:
```bash
uv run python scripts\smoke_extraction_snippets.py
uv run python scripts\smoke_financial_reports.py
```
