"""Quick end-to-end test for news.news_miner.

Runs `fetch_company_press_releases` for a few sample companies and prints a JSON
summary with counts and whether `content` was extracted per item.

Intended for local smoke testing; network may be rate-limited.
"""
import json
import sys
import os
# Ensure repository root is on sys.path so package imports work when running the script
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from news.news_miner import fetch_company_press_releases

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
