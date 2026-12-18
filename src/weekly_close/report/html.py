"""The report as a styled HTML page, for reading on a desktop browser.

The page is rendered from the report's data (the ``.json`` file saved next
to every report) with the ``report.html.j2`` template: the two-minute summary
as the lead, overview sections in two columns, then one card per stock.
Gains are blue and losses orange, which also reads for red-green colour
blindness. Every run writes the page itself; this module's command rebuilds
it, e.g. after a template change.

Run it with ``python -m weekly_close.report.html [report.json|report.md]``;
the page is written next to the report, so the chart paths keep working.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from collections.abc import Sequence

from weekly_close.paths import OUTPUT_DIR

# A signed change such as +2.14%, -0.55%, −7.03% or +23 bp, not inside a word.
_SIGNED_CHANGE_RE = re.compile(r"(?<![\w.])([+\-−])(\d[\d,]*(?:\.\d+)?)(\s?(?:%|bp))")
_TAG_SPLIT_RE = re.compile(r"(<[^>]+>)")

STYLE = """
:root { --paper:#F7F5F0; --card:#FFFFFF; --ink:#1B1B1B; --muted:#5C5A55;
        --rule:#D9D5CC; --hair:#ECE8E0; --up:#1F5FA8; --down:#B4530A; }
* { box-sizing: border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
       font:15px/1.5 Inter, "Segoe UI", system-ui, sans-serif; }
.page { max-width:1240px; margin:0 auto; padding:40px 32px 64px; }
.site-notice { margin:0 0 20px; padding:10px 16px; border:1px dashed var(--muted); border-radius:6px;
               background:var(--card); color:var(--muted); font-size:13px; }
header { border-bottom:3px double var(--ink); padding-bottom:14px; margin-bottom:24px; }
header h1 { margin:0; font:700 52px/1.05 Newsreader, Georgia, serif; }
header p { margin:6px 0 0; color:var(--muted); font-size:13px; }
h2, h3 { font-family: Newsreader, Georgia, serif; }
h2 { margin:0 0 10px; font-size:26px; }
h3 { margin:18px 0 6px; font-size:18px; }
.lead { background:var(--card); border:1px solid var(--rule); border-left:4px solid var(--ink);
        border-radius:6px; padding:18px 24px; margin-bottom:20px; font-size:16px; }
.lead ul { margin:0; display:flex; flex-direction:column; gap:4px; }
.signals { margin-bottom:20px; }
.signals ul { margin:0; }
nav.jump { display:flex; flex-wrap:wrap; gap:6px 14px; margin:28px 0 0; font-size:13px; color:var(--muted); }
nav.jump a { font-weight:600; }
.overview { display:grid; grid-template-columns:repeat(auto-fit, minmax(420px, 1fr)); gap:20px; }
.stocks { display:grid; grid-template-columns:repeat(auto-fill, minmax(520px, 1fr)); gap:20px; margin-top:32px; }
section, article { background:var(--card); border:1px solid var(--rule); border-radius:6px;
                   padding:18px 22px; min-width:0; overflow-x:auto; }
table { border-collapse:collapse; width:100%; font-size:14px; font-variant-numeric:tabular-nums; }
th, td { padding:6px 8px; border-bottom:1px solid var(--hair); text-align:left; }
th { font-weight:600; color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
td[align=right], th[align=right], td[style*="right"], th[style*="right"] { text-align:right; }
img { max-width:100%; height:auto; }
ul { padding-left:20px; }
a { color:var(--ink); text-decoration-color:#B9B4A8; }
a:hover { color:var(--up); }
.up { color:var(--up); font-weight:600; }
.down { color:var(--down); font-weight:600; }
.spark { display:block; overflow:visible; }
.spark polyline { stroke:var(--muted); }
.spark circle { fill:var(--muted); }
.spark.up polyline { stroke:var(--up); }
.spark.up circle { fill:var(--up); }
.spark.down polyline { stroke:var(--down); }
.spark.down circle { fill:var(--down); }
footer { margin-top:32px; color:var(--muted); font-size:12px; }
/* Follows the reader's system setting. Charts keep their light background. */
@media (prefers-color-scheme: dark) {
  :root { --paper:#16181B; --card:#1F2226; --ink:#E8E6E1; --muted:#A3A09A;
          --rule:#34383E; --hair:#2A2D32; --up:#7DB3FF; --down:#F2A65A; }
  a { text-decoration-color:#5C5A55; }
  img { background:#FFFFFF; border-radius:4px; }
}
/* Paper: one column, no navigation, stock cards kept whole where they fit. */
@media print {
  :root { --paper:#FFFFFF; }
  .page { max-width:none; padding:0; }
  nav.jump { display:none; }
  .overview, .stocks { display:block; }
  section, article { margin-bottom:12px; break-inside:avoid-page; }
  a { text-decoration:none; }
}
"""


# Extra rules for the web edition (``web.html.j2``) and its archive page.
WEB_STYLE = """
nav.edition { display:flex; flex-wrap:wrap; gap:4px 10px; font-size:13px; color:var(--muted); margin-bottom:10px; }
nav.edition a { font-weight:600; }
.pricechart { margin:8px 0 0; }
.pricechart .ranges { display:flex; gap:4px; margin-bottom:4px; }
.pricechart button { font:inherit; font-size:12px; padding:2px 10px; border:1px solid var(--rule);
                     border-radius:4px; background:var(--card); color:var(--muted); cursor:pointer; }
.pricechart button[aria-pressed=true] { background:var(--ink); color:var(--card); border-color:var(--ink); }
.pricechart svg { display:block; width:100%; height:auto; touch-action:none; }
.pricechart .line { fill:none; stroke:var(--muted); stroke-width:1.8; stroke-linejoin:round; }
.pricechart .up .line { stroke:var(--up); }
.pricechart .down .line { stroke:var(--down); }
.pricechart .grid { stroke:var(--hair); }
.pricechart .axis { fill:var(--muted); font-size:11px; }
.pricechart .cursor line { stroke:var(--muted); stroke-dasharray:3 3; }
.pricechart .cursor circle { fill:var(--ink); }
.pricechart figcaption { font-size:13px; color:var(--muted); min-height:1.5em; font-variant-numeric:tabular-nums; }
.page.archive { max-width:880px; }
/* Stock cards (web edition): headline first, details folded. */
.stocks { grid-template-columns:repeat(auto-fill, minmax(min(100%, 380px), 1fr)); align-items:start; }
article.card { padding:0; overflow:hidden; }
.card-head { padding:16px 20px 10px; border-bottom:1px solid var(--hair); }
.card-head h2 { font-size:22px; margin:0; }
.card-head .ticker { color:var(--muted); font:600 13px/1 Inter, "Segoe UI", system-ui, sans-serif; letter-spacing:.02em; }
.card-price { margin:4px 0 8px; font-size:14px; color:var(--muted); font-variant-numeric:tabular-nums; }
.card-price strong { color:var(--ink); font-size:16px; }
.card-trend { background:var(--paper); border-radius:4px; padding:6px 8px; }
.card-trend .spark { width:100%; height:48px; }
.card-trend .spark polyline { vector-effect:non-scaling-stroke; stroke-width:1.75; }
.card-trend .spark circle { display:none; }
.card-block { border:0; border-radius:0; padding:12px 20px; border-bottom:1px solid var(--hair); overflow:visible; }
.card-block h3 { margin:0 0 4px; font:600 14px/1.4 Inter, "Segoe UI", system-ui, sans-serif; }
.card-block p { margin:0; }
.hint { color:var(--muted); font-size:12px; font-weight:400; }
.scorecard dl { display:grid; grid-template-columns:max-content 1fr; gap:6px 18px; margin:6px 0; align-items:center; }
.scorecard dt { font-size:14px; }
.scorecard dd { margin:0; display:flex; align-items:center; gap:8px; }
.dots { display:inline-flex; gap:8px; }
.dots i { width:10px; height:10px; border-radius:50%; border:1.25px solid var(--rule); display:inline-block; }
.dots i.on { background:var(--up); border-color:var(--up); }
.move { font-size:12px; font-weight:600; }
.move.up { color:var(--up); }
.move.down { color:var(--down); }
.signals-list { margin:0; padding-left:18px; font-size:14px; }
.card-block.plain { margin:0; border-radius:0; }
.card-more { padding:10px 20px 16px; }
.card-more > summary { cursor:pointer; color:var(--up); font-weight:600; font-size:14px; }
.card-more[open] > summary { margin-bottom:6px; }
.card > p, .card > ul { padding:0 20px; }
@media print { .card-more > summary { display:none; } .card-more > * { display:block; } }
@media print { nav.edition, .pricechart .ranges { display:none; } }
"""


def color_changes(fragment: str) -> str:
    """Wrap signed changes in HTML text (not in tags) in up/down spans.

    Only for sentences that are already worded, such as the two-minute
    summary; tables and lists get their classes from the numbers directly.
    """
    parts = _TAG_SPLIT_RE.split(fragment)
    for index, part in enumerate(parts):
        if not part or part.startswith("<"):
            continue

        def wrap(match: re.Match[str]) -> str:
            css = "up" if match.group(1) == "+" else "down"
            return f'<span class="{css}">{match.group(0)}</span>'

        parts[index] = _SIGNED_CHANGE_RE.sub(wrap, part)
    return "".join(parts)


# Beginner mode only: "i" buttons that open a definition (the popover
# attribute, no script), the plain-language lines, and the switch that hides them.
BEGINNER_STYLE = """
.switch { display:flex; align-items:flex-start; gap:8px; margin:0 0 20px; font-size:14px; cursor:pointer; }
.switch input { flex:none; width:18px; height:18px; margin:1px 0 0; accent-color:var(--up); }
body:has(#plain-notes:not(:checked)) .plain { display:none; }
.plain { background:var(--paper); border-radius:6px; padding:4px 14px 8px; margin:10px 0; }
.plain h3 { margin-top:10px; }
.tip { display:inline-flex; align-items:center; justify-content:center; box-sizing:border-box;
       font:600 11px/1 Georgia, serif; width:18px; height:18px; padding:0; margin-left:4px; border-radius:50%;
       border:1px solid var(--muted); background:var(--card); color:var(--muted); cursor:pointer; vertical-align:1px; }
.tip:hover, .tip:focus-visible { border-color:var(--up); color:var(--up); }
[popover].term { max-width:min(340px, 90vw); padding:14px 16px; border:1px solid var(--rule); border-radius:8px;
                 background:var(--card); color:var(--ink); box-shadow:0 6px 24px rgba(0,0,0,.18); font-size:14px; }
[popover].term::backdrop { background:transparent; }
dl.words dt { font-weight:600; margin-top:8px; }
dl.words dd { margin:2px 0 0; }
@media print { .switch, .tip { display:none; } }
"""


def write_html_report(report_path: Path, audience: str = "standard") -> Path:
    """Write ``<report>.html`` from the report's ``.json`` data; returns its path.

    ``report_path`` may be the ``.json`` or the ``.md`` file of a report.
    Reports from before the data file existed can't be rendered.
    """
    from weekly_close.report.model import WeeklyReport
    from weekly_close.report.render import render_html

    data_path = Path(report_path).with_suffix(".json")
    if not data_path.is_file():
        raise FileNotFoundError(f"No report data next to {report_path} (expected {data_path.name})")
    html_path = data_path.with_suffix(".html")
    html_path.write_text(render_html(WeeklyReport.load(data_path), audience), encoding="utf-8")
    return html_path


def latest_report_data(output_dir: Path = OUTPUT_DIR) -> Path | None:
    reports = [p for p in Path(output_dir).glob("*.json") if p.is_file() and p.name.startswith("weekly_close_")]
    return max(reports, key=lambda p: p.stat().st_mtime, default=None)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m weekly_close.report.html",
        description="Write the HTML page for a report (default: the newest report in output/).",
    )
    parser.add_argument("report", nargs="?", type=Path, help="the report's .json or .md file")
    parser.add_argument(
        "--beginner",
        action="store_true",
        help="beginner mode: plain-language notes and definitions for every term",
    )
    args = parser.parse_args(argv)
    report_path = args.report or latest_report_data()
    if report_path is None:
        print("No report found. Generate one first.", file=sys.stderr)
        return 1
    try:
        print(write_html_report(Path(report_path), "beginner" if args.beginner else "standard"))
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
