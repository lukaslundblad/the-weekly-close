"""Test script for financial report detection in Cision miner."""
import json
import sys
import os

# Ensure repository root is on sys.path
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from news.news_miner import fetch_company_press_releases

# Test for financial reports (especially Q2 2026 reports - should be recent)
targets = [
    ("Volvo", None),
    ("Ericsson", None),
]

print("=== Testing Financial Report Detection in Cision RSS ===\n")

results = []
for name, ticker in targets:
    print(f"Searching for announcements (including financial reports): {name}")
    try:
        items = fetch_company_press_releases(name, ticker=ticker, max_items=10, timeout=10)
        
        # Separate financial reports from news
        financial_reports = [it for it in items if it.get('type') == 'FinancialReport']
        other_news = [it for it in items if it.get('type') != 'FinancialReport']
        
        summary = {
            "company": name,
            "total_items": len(items),
            "financial_reports": len(financial_reports),
            "other_news": len(other_news),
            "items": []
        }
        
        # Add financial reports first (prioritized)
        for it in financial_reports:
            has_content = bool(it.get('content'))
            content_len = len(it.get('content', '')) if has_content else 0
            summary["items"].append({
                "type": it.get("type"),
                "title": it.get("title"),
                "pubDate": it.get("pubDate"),
                "has_content": has_content,
                "content_len": content_len,
                "link": it.get("link"),
            })
        
        # Add other news
        for it in other_news[:3]:  # just first 3 other news items
            has_content = bool(it.get('content'))
            content_len = len(it.get('content', '')) if has_content else 0
            summary["items"].append({
                "type": it.get("type"),
                "title": it.get("title"),
                "pubDate": it.get("pubDate"),
                "has_content": has_content,
                "content_len": content_len,
                "link": it.get("link"),
            })
        
        results.append(summary)
        print(f"  Found {len(items)} total items ({len(financial_reports)} financial reports, {len(other_news)} other news)\n")
    except Exception as e:
        print(f"  Error: {e}\n")
        results.append({"company": name, "error": str(e)})

print("=== Full JSON Results ===\n")
print(json.dumps(results, indent=2, ensure_ascii=False))
