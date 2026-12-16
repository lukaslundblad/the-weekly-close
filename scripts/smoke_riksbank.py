"""Smoke check: the Swedish rates panel against the live Riksbank SWEA API (live network).

Not a test. Makes four calls (the keyless limit is five a minute), prints the
raw answer for the first series and the panel:

    uv run python scripts/smoke_riksbank.py
"""
from datetime import date, timedelta

from weekly_close.rates import BASE_URL, SERIES, _get_json, fetch_rates


def main():
    series = SERIES[0][0]
    start = (date.today() - timedelta(days=10)).isoformat()
    print("Raw answer:", _get_json(f"{BASE_URL}/Observations/{series}/{start}/{date.today().isoformat()}"))
    panel = fetch_rates()
    for row in panel.rows:
        change = "n/a" if row.week_change is None else f"{row.week_change * 10_000:+.0f} bp"
        print(f"  {row.name:<28} {row.value * 100:5.2f}%  {change:>8}  ({row.as_of})")
    if panel.missing:
        print("  missing:", ", ".join(panel.missing))


if __name__ == "__main__":
    main()
