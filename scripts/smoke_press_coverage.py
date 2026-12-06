"""Smoke check: which watchlist companies have their own press releases on Cision (live network).

Not a test. For each stock in watchlist.txt (or the tickers given), looks up
the company name on Yahoo, searches Cision the way the report does, and
prints how many releases it found and the newest date. Companies with none
are the ones a second source such as MFN would have to cover:

    uv run python scripts/smoke_press_coverage.py
    uv run python scripts/smoke_press_coverage.py BRAV.ST SWEC-B.ST
"""
import sys
from datetime import datetime, timezone

from weekly_close import yahoo
from weekly_close.news.cision import company_search_name, fetch_company_press_releases
from weekly_close.watchlist import load_watchlist

# A company whose newest release is older than this is reported as stale.
STALE_DAYS = 120


def coverage(ticker: str) -> tuple[str | None, int, str | None]:
    """(search name, releases found, newest publish date)."""
    name = company_search_name(yahoo.info(ticker).get("longName") or yahoo.info(ticker).get("shortName"))
    if not name:
        return None, 0, None
    releases = fetch_company_press_releases(name, ticker=ticker, max_items=10, fetch_content=False)
    dates = sorted((item.get("pubDate") or "")[:10] for item in releases if item.get("pubDate"))
    return name, len(releases), dates[-1] if dates else None


def main(tickers: list[str]) -> int:
    today = datetime.now(timezone.utc).date()
    missing, stale = [], []
    with yahoo.run_cache():
        for ticker in tickers:
            name, count, newest = coverage(ticker)
            note = ""
            if count == 0:
                missing.append(ticker)
                note = "  <- none found"
            elif newest and (today - datetime.fromisoformat(newest).date()).days > STALE_DAYS:
                stale.append(ticker)
                note = f"  <- newest is over {STALE_DAYS} days old"
            print(f"{ticker:<12} {name or '(no name on Yahoo)':<36} {count:>2} release(s), newest {newest or '-'}{note}")
    print(f"\n{len(tickers) - len(missing)} of {len(tickers)} companies found on Cision.")
    if missing or stale:
        print("Check these on mfn.se:", ", ".join(missing + stale))
    return 0


if __name__ == "__main__":
    args = sys.argv[1:] or [entry.ticker for entry in load_watchlist()]
    if not args:
        print("No tickers: add some to watchlist.txt or pass them as arguments.", file=sys.stderr)
        raise SystemExit(1)
    raise SystemExit(main(args))
