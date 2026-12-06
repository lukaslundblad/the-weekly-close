"""Smoke check: Finansinspektionen's insider and short registers (live network).

Not a test. Prints what the report would show for a few company names, plus
how many rows each register returned, so a changed file format shows up:

    uv run python scripts/smoke_fi_registers.py "Sweco AB (publ)" "AB Volvo (publ)"
"""
import sys
from datetime import date

from weekly_close.fi_registers import (
    SHORT_REGISTER_PAGES,
    _get,
    html_table_rows,
    short_aggregate_candidates,
    fetch_insider_purchases,
    fetch_short_positions,
    issuer_key,
    read_spreadsheet_rows,
    summarize_purchases,
)

DEFAULT_NAMES = ["AB Volvo (publ)", "Telefonaktiebolaget LM Ericsson (publ)", "Sweco AB (publ)", "Investor AB (publ)"]


def show_short_file():
    """Download-looking links on FI's register pages, which address answered, and the file's first rows."""
    import re

    table_found = False
    for page in SHORT_REGISTER_PAGES:
        data = _get(page)
        print(f"Page {page}: {'failed' if data is None else f'{len(data):,} bytes'}")
        if data is None:
            continue
        text = data.decode("utf-8", errors="replace")
        rows = html_table_rows(text)
        table_found = table_found or len(rows) > 50
        print(f"  table rows on the page: {len(rows)}")
        for row in rows[:4] + rows[-2:]:
            print(f"  row: {row}")
        links = sorted(set(re.findall(r"""(?:href|action|data-[\w-]+)=["']([^"']+)["']""", text)))
        for link in links:
            if re.search(r"get|aggreg|xlsx|ods|download|ladda|fil", link, re.IGNORECASE):
                print(f"  link: {link}")
    if table_found:
        return  # the report reads the page's table; the file is only a fallback
    for url in short_aggregate_candidates():
        data = _get(url)
        if data is None:
            continue
        print(f"Answer from {url} ({len(data):,} bytes, starts {data[:4]!r})")
        if data[:2] != b"PK":
            print("  not a spreadsheet (probably an HTML page); trying the next address")
            continue
        try:
            for row in read_spreadsheet_rows(data)[:6]:
                print(f"  {row}")
        except Exception as exc:
            print(f"  could not read it: {exc!r}")
        return
    print("No short positions address answered with a spreadsheet")


def main(names):
    show_short_file()
    today = date.today()
    purchases = fetch_insider_purchases(today)
    shorts = fetch_short_positions()
    print(f"Insider purchases in the last 14 days: {'failed' if purchases is None else len(purchases)}")
    print(f"Issuers in the short positions file: {'failed' if shorts is None else len(shorts)}")
    for name in names:
        print(f"\n{name} (key: {issuer_key(name)})")
        summary = summarize_purchases(purchases or [], name)
        if summary:
            print(f"  {len(summary.purchases)} purchase(s) by {summary.people} insider(s), cluster: {summary.cluster}")
            for p in summary.purchases[:5]:
                print(f"  - {p.trade_date} {p.person} ({p.role}) {p.shares:,.0f} shares at {p.price} {p.currency}")
        else:
            print("  no insider purchases")
        position = (shorts or {}).get(issuer_key(name))
        print(f"  short interest: {position.percent * 100:.2f}% on {position.as_of}" if position else "  short interest: below 0.1% or not matched")


if __name__ == "__main__":
    main(sys.argv[1:] or DEFAULT_NAMES)
