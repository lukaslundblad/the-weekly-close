"""Smoke check: earnings surprises and estimate revisions against live Yahoo data (live network).

Not a test. Shows how many watchlist stocks Yahoo has analyst estimates for;
smaller Swedish companies often have none:

    uv run python scripts/smoke_estimates.py VOLV-B.ST SWEC-B.ST BRAV.ST
"""
import sys

from weekly_close import yahoo
from weekly_close.estimates import fetch_estimates

DEFAULT_TICKERS = ["VOLV-B.ST", "SWEC-B.ST", "ERIC-B.ST", "SHB-A.ST", "BRAV.ST"]


def main(tickers):
    covered = 0
    with yahoo.run_cache():
        for ticker in tickers:
            estimates = fetch_estimates(ticker)
            print(f"\n{ticker}")
            if estimates is None:
                print("  no surprise or revision data")
                continue
            covered += 1
            print(f"  surprise:  {estimates.surprise}")
            print(f"  revisions: {estimates.revisions}")
    print(f"\n{covered} of {len(tickers)} stocks have estimate data.")


if __name__ == "__main__":
    main(sys.argv[1:] or DEFAULT_TICKERS)
