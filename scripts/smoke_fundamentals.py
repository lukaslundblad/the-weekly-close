"""Smoke check: the new fundamentals and momentum against live Yahoo data (live network).

Not a test. Run it after a yfinance upgrade, or to see which watchlist
stocks Yahoo has statements for:

    uv run python scripts/smoke_fundamentals.py VOLV-B.ST SWEC-B.ST SHB-A.ST
"""
import sys

from weekly_close import yahoo
from weekly_close.fundamentals import fetch_fundamentals, fetch_momentum

DEFAULT_TICKERS = ["VOLV-B.ST", "SWEC-B.ST", "ERIC-B.ST", "SHB-A.ST", "INVE-B.ST"]


def _fmt(key, value):
    if value is None:
        return "N/A"
    if key in ("f_score", "f_score_checks"):
        return str(value)
    if key in ("ev_to_ebit", "net_debt_to_ebitda", "interest_cover", "dividend_cover"):
        return f"{value:.2f}"
    return f"{value * 100:+.2f}%" if key in ("momentum_12_1", "operating_margin_change") else f"{value * 100:.2f}%"


def main(tickers):
    with yahoo.run_cache():
        for ticker in tickers:
            info = yahoo.info(ticker)
            values = {**fetch_fundamentals(ticker), "momentum_12_1": fetch_momentum(ticker)}
            currencies = f"price {info.get('currency')}, statements {info.get('financialCurrency')}"
            print(f"\n{ticker} ({currencies})")
            for key, value in values.items():
                print(f"  {key:<24} {_fmt(key, value)}")


if __name__ == "__main__":
    main(sys.argv[1:] or DEFAULT_TICKERS)
