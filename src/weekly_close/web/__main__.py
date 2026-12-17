"""Build the web edition: ``python -m weekly_close.web [--site DIR] [report.json ...]``.

Adds the given reports (default: the newest report in ``output/``) to the
site folder as their weeks, then rebuilds every page. ``--no-add`` only
rebuilds, e.g. after a template change. Prints the site folder's path.
Nothing is published; the workflow in ``.github/workflows/`` does that.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from collections.abc import Sequence

from weekly_close.report.html import latest_report_data
from weekly_close.report.render import report_audience
from weekly_close.web.site import SITE_DIR, add_edition, build_site


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m weekly_close.web",
        description="Add reports to the web edition and rebuild its pages.",
    )
    parser.add_argument("reports", nargs="*", type=Path, help="report .json files (default: the newest)")
    parser.add_argument("--site", type=Path, default=SITE_DIR, help=f"site folder (default: {SITE_DIR})")
    parser.add_argument("--no-add", action="store_true", help="only rebuild the pages already in the site")
    parser.add_argument(
        "--beginner",
        action="store_true",
        help="beginner mode for the week pages (or WEEKLY_CLOSE_AUDIENCE=beginner)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    if not args.no_add:
        reports = args.reports or [latest_report_data()]
        if reports == [None]:
            print("No report found. Generate one first.", file=sys.stderr)
            return 1
        for report in reports:
            data_path = Path(report).with_suffix(".json")
            if not data_path.is_file():
                print(f"No report data at {data_path}", file=sys.stderr)
                return 1
            add_edition(data_path, args.site)
    editions = build_site(args.site, report_audience("beginner" if args.beginner else None))
    print(f"{len(editions)} edition(s) in {args.site}", file=sys.stderr)
    print(Path(args.site).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
