"""Test script for Nasdaq Stockholm announcements fetcher."""
import json
import sys
import os

# Ensure repository root is on sys.path
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from news.nasdaq_stockholm_fetcher import fetch_company_announcements, search_isins_by_name

# Test targets
targets = [
    ("Volvo", None),
    ("Ericsson", None),
    ("H&M", None),
]

print("=== Testing Nasdaq Stockholm ISIN Search ===\n")
for name, _ in targets[:1]:
    print(f"Searching for ISINs: {name}")
    isins = search_isins_by_name(name, timeout=8)
    print(f"  Found {len(isins)} results:")
    for r in isins:
        print(f"    - {r.get('isin')}: {r.get('name')} ({r.get('symbol')})")
    print()

print("=== Testing Nasdaq Stockholm Announcements Fetch ===\n")
results = []
for name, ticker in targets:
    print(f"Fetching announcements for: {name}")
    try:
        items = fetch_company_announcements(name, max_items=5, timeout=8)
        summary = {
            "company": name,
            "count": len(items),
            "items": []
        }
        for it in items:
            summary["items"].append({
                "type": it.get("type"),
                "title": it.get("title"),
                "pubDate": it.get("pubDate"),
                "link": it.get("link"),
            })
        results.append(summary)
        print(f"  Found {len(items)} announcements\n")
    except Exception as e:
        print(f"  Error: {e}\n")
        results.append({"company": name, "error": str(e)})

print("=== Full JSON Results ===\n")
print(json.dumps(results, indent=2, ensure_ascii=False))
