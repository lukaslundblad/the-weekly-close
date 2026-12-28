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
.overview + .us-cfo { margin-top:20px; }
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


# Extra rules for the web edition (``web.html.j2``), its archive page and dashboard.
WEB_STYLE = """
:root { --serif:Newsreader, Georgia, "Times New Roman", serif; --sans:Inter, "Segoe UI", system-ui, sans-serif; }
body { line-height:1.5; overflow-wrap:break-word; }
.page { max-width:1200px; padding:24px 32px 56px; }
.page.archive { max-width:880px; }
nav.edition { display:flex; flex-wrap:wrap; gap:4px 20px; font-size:14px; margin-bottom:28px; }
nav.edition a { color:var(--muted); font-weight:500; text-decoration:none; padding:4px 0; }
nav.edition.below { margin:12px 0 20px; }
nav.edition a:hover { color:var(--ink); text-decoration:underline; }
header.masthead { display:flex; flex-wrap:wrap; align-items:baseline; justify-content:space-between; gap:4px 32px;
                  border-bottom:2px solid var(--ink); padding-bottom:12px; margin-bottom:0; }
header.masthead h1 { font:700 44px/1.1 var(--serif); letter-spacing:-.01em; }
header.masthead p { margin:0; display:flex; flex-wrap:wrap; gap:0 16px; font-size:15px; }
header.masthead p strong { color:var(--ink); }
section h2, .stocks-head h2 { font:700 22px/1.25 var(--serif); margin:0 0 12px; }
section, article { border-radius:8px; padding:20px 24px; }
section p { margin:0 0 10px; }
section p:last-child { margin-bottom:0; }
.hint { color:var(--muted); font-size:13px; font-weight:400; }
.num { text-align:right; white-space:nowrap; }
.ticker { color:var(--muted); font-size:13px; font-weight:400; white-space:nowrap; }
dl, dd { margin:0; }
/* The week in four numbers. */
.figures { display:grid; grid-template-columns:repeat(4, 1fr); border-bottom:1px solid var(--rule); margin-bottom:24px; }
.figures > div { padding:18px 24px 18px 0; }
.figures > div + div { border-left:1px solid var(--rule); padding-left:24px; }
.figures dt { font-size:14px; color:var(--muted); }
.figures dd:not(.hint) { font-size:30px; line-height:1.25; font-weight:600; letter-spacing:-.02em; font-variant-numeric:tabular-nums; }
.split { display:grid; grid-template-columns:minmax(0, 7fr) minmax(0, 5fr); gap:20px; align-items:start; }
/* Few signals: beside the summary, with the dates across below. Many: a column of their own, the dates under the summary. */
.split > .coming { grid-column:1 / -1; }
.split:not(.busy) { align-items:stretch; }
.split:not(.busy) .dates { columns:2; column-gap:48px; }
.split.busy { grid-template-rows:auto 1fr; }
.split.busy > .signals { grid-column:2; grid-row:1 / 3; }
.split.busy > .lead, .split.busy > .coming { grid-column:1; }
.split > :only-child { grid-column:1 / -1; }
.lead, .signals { margin:0; border-left:1px solid var(--rule); font-size:15px; }
.lead h2 { font-size:26px; }
.brief > div { display:grid; grid-template-columns:168px minmax(0, 1fr); gap:0 16px; padding:9px 0; border-top:1px solid var(--hair); }
.brief dt { font-weight:600; }
.events > div + div { margin-top:10px; }
.events dt, .dates dt { font-weight:600; }
.dates > div { break-inside:avoid; display:grid; grid-template-columns:88px minmax(0, 1fr); gap:0 12px; padding:3px 0; }
.wide { margin-top:20px; }
.masthead + .switch { margin:14px 0; }
.wide tbody tr:last-child td { border-bottom:0; }
.wide th { text-transform:none; letter-spacing:0; font-size:13px; }
.wide th:first-child, .wide td:first-child { padding-left:0; }
.wide th:last-child, .wide td:last-child { padding-right:0; }
.tips { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:16px 48px; margin-bottom:14px; }
.tips h3 { margin:0 0 6px; font:600 14px/1.4 var(--sans); color:var(--muted); }
.tips dl > div { padding:9px 0; border-top:1px solid var(--hair); }
.tips dt { font-weight:600; }
.stocklist { font-size:15px; }
.stocklist td { padding-top:9px; padding-bottom:9px; }
.stocklist td:first-child a { font-weight:600; margin-right:4px; }
.stocklist .trend { width:150px; padding-left:32px; }
.wide .dividends td { padding-top:7px; padding-bottom:7px; }
.dividends .trend-words { padding-left:32px; }
.market-columns { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:0 48px; margin-bottom:14px; }
.market-columns table { table-layout:fixed; }
.market-columns th.num { width:72px; }
.market-columns th.num:nth-child(2) { width:112px; }
.market-columns table + table { margin-top:18px; }
.market-columns th:first-child { color:var(--ink); }
.flag { display:block; color:var(--muted); font-size:12px; }
/* Stock cards: the headline first, the details folded. */
.stocks-head { display:flex; flex-wrap:wrap; align-items:baseline; gap:0 20px; margin:40px 0 14px; }
.stocks-head h2 { font-size:26px; margin:0; }
.stocks-head p { margin:0; }
.stocks { grid-template-columns:repeat(2, minmax(0, 1fr)); align-items:start; margin-top:0; }
article { scroll-margin-top:16px; }
article.card { padding:0; overflow:hidden; }
article.card:target { border-color:var(--ink); }
.card-head { display:flex; flex-wrap:wrap; justify-content:space-between; gap:6px 16px; border:0; margin:0; padding:18px 20px 10px; }
.card-head h2 { font:700 21px/1.25 var(--serif); margin:0; }
.card-price { margin-left:auto; margin:0; font-size:13px; color:var(--muted); font-variant-numeric:tabular-nums; text-align:right; }
.card-price .nowrap { white-space:nowrap; }
.card-price strong { display:block; color:var(--ink); font-size:18px; line-height:1.45; }
.card-trend { padding:0 20px 12px; }
.card-trend .spark { width:100%; height:48px; }
.card-trend .spark polyline { vector-effect:non-scaling-stroke; stroke-width:1.75; }
.card-trend .spark circle { display:none; }
.card-block { border:0; border-radius:0; padding:12px 20px; border-top:1px solid var(--hair); overflow:visible; }
.card-block h3 { margin:0 0 4px; font:600 14px/1.4 var(--sans); }
.card-block p { margin:0; }
.scorecard dl { display:grid; grid-template-columns:repeat(5, minmax(0, 1fr)); gap:8px; margin-top:6px; }
.scorecard dt { font-size:12.5px; color:var(--muted); }
.scorecard dd { display:flex; align-items:center; gap:5px; min-height:16px; }
.dots { display:grid; grid-template-columns:repeat(5, 1fr); gap:2px; flex:1; max-width:84px; }
.dots i { height:6px; border-radius:1px; background:var(--rule); }
.dots i.on { background:var(--ink); }
.move { font-size:12px; line-height:1; font-weight:600; }
.signals-list { margin:0; padding-left:18px; }
.card-block.plain { margin:0; border-radius:0; }
.card-more { padding:0 20px; border-top:1px solid var(--hair); }
.card-more > summary { cursor:pointer; color:var(--up); font-weight:600; font-size:14px; padding:12px 0; }
.card-more[open] { padding-bottom:16px; }
.card-more h3 { font:600 15px/1.4 var(--sans); margin:20px 0 6px; }
.card-more ul { margin:0 0 10px; }
.card-more ul.metrics { list-style:none; padding:0; font-size:14px; font-variant-numeric:tabular-nums; }
.metrics li { display:flex; justify-content:space-between; gap:16px; padding:5px 0; border-bottom:1px solid var(--hair); }
.metrics li span:last-child { text-align:right; }
.scroll { overflow-x:auto; }
.peers { font-size:13px; }
.peers th { text-transform:none; letter-spacing:0; white-space:normal; vertical-align:bottom; }
.peers th:first-child, .peers td:first-child { padding-left:0; }
.peers .own td, .peers .middle td { font-weight:600; }
.card > p, .card > ul { margin:0; padding:0 20px 18px; color:var(--muted); }
.pricechart { margin:8px 0 0; }
.pricechart .ranges { display:flex; gap:4px; margin-bottom:4px; }
.pricechart button { font:inherit; font-size:13px; padding:4px 12px; border:1px solid var(--rule);
                     border-radius:4px; background:var(--card); color:var(--muted); cursor:pointer; }
.pricechart button[aria-pressed=true] { background:var(--ink); color:var(--card); border-color:var(--ink); }
.pricechart svg { display:block; width:100%; height:auto; touch-action:pan-y; }
.pricechart .line { fill:none; stroke:var(--muted); stroke-width:1.8; stroke-linejoin:round; }
.pricechart .up .line { stroke:var(--up); }
.pricechart .down .line { stroke:var(--down); }
.pricechart .grid { stroke:var(--hair); }
.pricechart .axis { fill:var(--muted); font-size:11px; }
.pricechart .cursor line { stroke:var(--muted); stroke-dasharray:3 3; }
.pricechart .cursor circle { fill:var(--ink); }
.pricechart figcaption { font-size:13px; color:var(--muted); min-height:1.5em; font-variant-numeric:tabular-nums; }
@media (max-width:960px) {
  .split, .stocks, .market-columns, .tips { grid-template-columns:minmax(0, 1fr); }
  .split.busy > .signals { grid-column:1; grid-row:auto; }
  .split:not(.busy) .dates { columns:auto; }
  .market-columns > div + div { margin-top:18px; }
}
@media (max-width:700px) {
  .page { padding:16px 16px 40px; }
  nav.edition { margin-bottom:18px; }
  header.masthead h1 { font-size:34px; }
  .figures { grid-template-columns:1fr 1fr; margin-bottom:16px; }
  .figures > div, .figures > div + div { padding:12px 0; border-left:0; }
  .figures > div:nth-child(even) { border-left:1px solid var(--rule); padding-left:16px; }
  .figures > div:nth-child(n+3) { border-top:1px solid var(--rule); }
  .figures dd:not(.hint) { font-size:24px; }
  .split, .stocks { gap:14px; }
  .wide { margin-top:14px; }
  section, .lead { padding:16px; }
  .brief > div { grid-template-columns:minmax(0, 1fr); }
  .which, .stocklist .last, .stocklist .today, .stocklist .trend { display:none; }
  .stocklist .ticker { display:block; }
  .dividends .trend-words, .dividends .yield, .yeartable .yield, .dividends .num .hint { display:none; }
  .wide th, .wide td { padding-left:4px; padding-right:4px; }
  .market-columns table { font-size:13px; }
  .market-columns th.num { width:64px; }
  .market-columns th.num:nth-child(2) { width:98px; }
  .card-head { padding:16px 16px 10px; }
  .card-price { text-align:left; width:100%; }
  .card-trend { padding:0 16px 12px; }
  .card-block { padding:12px 16px; }
  .card-more { padding:0 16px; }
  .scorecard dl { grid-template-columns:repeat(3, minmax(0, 1fr)); }
  .card > p { padding:0 16px 16px; }
}
@media print {
  nav.edition, .pricechart .ranges, .card-more > summary { display:none; }
  .card-more > * { display:block; }
}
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


# Beginner mode: the button that turns it on, "i" buttons that open a
# definition (the popover attribute, no script) and the plain-language lines.
# Every page has them; they show only while the button is on.
BEGINNER_STYLE = """
.switch { display:flex; width:fit-content; flex-wrap:wrap; align-items:center; gap:2px 10px; margin:0 0 20px; padding:8px 16px 8px 10px;
          border:1px solid var(--rule); border-radius:20px; background:var(--card); font-size:14px; cursor:pointer; }
.switch:hover { border-color:var(--ink); }
.switch span { color:var(--muted); }
.switch input { appearance:none; flex:none; width:36px; height:20px; margin:0; border-radius:10px; cursor:pointer;
                background:var(--muted); transition:background .15s; }
.switch input::before { content:""; display:block; width:16px; height:16px; margin:2px; border-radius:50%;
                        background:var(--card); transition:transform .15s; }
.switch input:checked { background:var(--up); }
.switch input:checked::before { transform:translateX(16px); }
.switch input:focus-visible { outline:2px solid var(--up); outline-offset:2px; }
body:has(#beginner-mode:not(:checked)) :is(.plain, .tip) { display:none; }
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
