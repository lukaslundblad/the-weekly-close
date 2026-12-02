"""Smoke check: print financial-report items and content snippets from Cision (live network)."""
from strattonoakbot.news.cision import fetch_company_press_releases

targets = [
    "Volvo",
    "Ericsson",
]
for name in targets:
    print('\n===', name, '===')
    items = fetch_company_press_releases(name, max_items=10, timeout=10)
    print('total items:', len(items))
    match_count = 0
    for it in items:
        if it.get('type') == 'FinancialReport':
            match_count += 1
            print('\n-- financial report item', match_count, '--')
            print('TITLE:', it.get('title'))
            print('LINK:', it.get('link'))
            print('PUBDATE:', it.get('pubDate'))
            print('HAS_CONTENT:', bool(it.get('content')))
            if it.get('content'):
                text = it.get('content')
                print('CONTENT START:')
                print(text[:1200].replace('\n', ' '))
                print('...')
    if match_count == 0:
        print('No financial report items found for', name)
