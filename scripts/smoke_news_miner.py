"""Smoke check: end-to-end run of the Cision news miner (live network).

Runs `fetch_company_press_releases` for a few sample companies and prints a JSON
summary with counts and whether `content` was extracted per item.

Intended for local smoke testing; network may be rate-limited.
"""
import json

from strattonoakbot.news.cision import fetch_company_press_releases

targets = [
    ("Volvo", None),
    ("Ericsson", None),
    ("Spotify", None),
]

results = []
for name, ticker in targets:
    try:
        items = fetch_company_press_releases(name, ticker=ticker, max_items=5, timeout=8)
    except Exception as e:
        results.append({"company": name, "error": str(e)})
        continue
    summary = {"company": name, "count": len(items), "items": []}
    for it in items:
        link = it.get("link")
        has_content = bool(it.get("content"))
        content_len = len(it.get("content", "")) if has_content else 0
        summary["items"].append({
            "title": it.get("title"),
            "link": link,
            "pubDate": it.get("pubDate"),
            "has_content": has_content,
            "content_len": content_len,
        })
    results.append(summary)

print(json.dumps(results, indent=2))
