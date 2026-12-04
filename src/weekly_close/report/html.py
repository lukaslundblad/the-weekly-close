"""HTML version of the Markdown report, for reading on a desktop browser.

First step towards the newspaper-style report (see the roadmap): the
Markdown report is converted as it is, then laid out as a page: overview
sections (world markets, index summary, watchlist table) at the top in two
columns, then one card per stock. Gains are blue and losses orange, which
also reads for red-green colour blindness.

Run it with ``python -m weekly_close.report.html [report.md]``; the page is
written next to the report, so the chart paths (``graphs/...``) keep working.
"""
from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path
from typing import Sequence

import markdown

from weekly_close.paths import OUTPUT_DIR

# Report sections that are overviews rather than one stock.
OVERVIEW_SECTIONS = ("world markets", "index summary", "watchlist", "at a glance")
# Shown full width above everything else, like a newspaper's lead.
LEAD_SECTIONS = ("the week in two minutes",)

# A signed change such as +2.14%, -0.55%, −7.03% or +23 bp, not inside a word.
_SIGNED_CHANGE_RE = re.compile(r"(?<![\w.])([+\-−])(\d[\d,]*(?:\.\d+)?)(\s?(?:%|bp))")
_TAG_SPLIT_RE = re.compile(r"(<[^>]+>)")
_H2_SPLIT_RE = re.compile(r"(?=<h2[ >])")
_H2_TEXT_RE = re.compile(r"<h2[^>]*>(.*?)</h2>", re.S)
_H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S)

STYLE = """
:root { --paper:#F7F5F0; --card:#FFFFFF; --ink:#1B1B1B; --muted:#5C5A55;
        --rule:#D9D5CC; --hair:#ECE8E0; --up:#1F5FA8; --down:#B4530A; }
* { box-sizing: border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
       font:15px/1.5 Inter, "Segoe UI", system-ui, sans-serif; }
.page { max-width:1240px; margin:0 auto; padding:40px 32px 64px; }
header { border-bottom:3px double var(--ink); padding-bottom:14px; margin-bottom:24px; }
header h1 { margin:0; font:700 52px/1.05 Newsreader, Georgia, serif; }
header p { margin:6px 0 0; color:var(--muted); font-size:13px; }
h2, h3 { font-family: Newsreader, Georgia, serif; }
h2 { margin:0 0 10px; font-size:26px; }
h3 { margin:18px 0 6px; font-size:18px; }
.lead { background:var(--card); border:1px solid var(--rule); border-left:4px solid var(--ink);
        border-radius:6px; padding:18px 24px; margin-bottom:20px; font-size:16px; }
.lead ul { margin:0; display:flex; flex-direction:column; gap:4px; }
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


def _color_changes(fragment: str) -> str:
    """Wrap signed changes in text (not in tags or links) in up/down spans."""
    parts = _TAG_SPLIT_RE.split(fragment)
    for index, part in enumerate(parts):
        if not part or part.startswith("<"):
            continue

        def wrap(match: re.Match[str]) -> str:
            css = "up" if match.group(1) == "+" else "down"
            return f'<span class="{css}">{match.group(0)}</span>'

        parts[index] = _SIGNED_CHANGE_RE.sub(wrap, part)
    return "".join(parts)


def _escape_raw_html(markdown_text: str) -> str:
    """Treat ``<`` as text: news titles come from outside and must not become markup."""
    return markdown_text.replace("<", "&lt;")


def _section_title(fragment: str) -> str:
    match = _H2_TEXT_RE.search(fragment)
    return re.sub(r"<[^>]+>", "", match.group(1)).strip() if match else ""


def _anchor(name: str, index: int) -> str:
    """A safe, unique element id for a stock card, e.g. ``stock-swec-b-st``."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    return f"stock-{slug}" if slug else f"stock-{index + 1}"


def render_html(markdown_text: str) -> str:
    """The full HTML page for a Markdown report."""
    body = markdown.markdown(
        _escape_raw_html(markdown_text),
        extensions=["tables", "sane_lists"],
        output_format="html",
    )
    body = _color_changes(body)

    title = "The Weekly Close"
    intro = ""
    first, *rest = _H2_SPLIT_RE.split(body)
    h1 = _H1_RE.search(first)
    if h1:
        title = re.sub(r"<[^>]+>", "", h1.group(1)).strip() or title
        intro = _H1_RE.sub("", first, count=1).strip()
    elif first.strip():
        intro = first.strip()

    lead, overview, stocks, jump_links = [], [], [], []
    for fragment in rest:
        name = _section_title(fragment)
        if name.casefold() in LEAD_SECTIONS:
            lead.append(f'<section class="lead">{fragment}</section>')
        elif name.casefold() in OVERVIEW_SECTIONS:
            # The "Watchlist" heading only introduces the stocks; keep it if it has content.
            if name.casefold() == "watchlist" and not re.sub(r"<h2.*?</h2>", "", fragment, flags=re.S).strip():
                continue
            overview.append(f"<section>{fragment}</section>")
        else:
            anchor = _anchor(name, len(stocks))
            stocks.append(f'<article id="{anchor}">{fragment}</article>')
            jump_links.append(f'<a href="#{anchor}">{html.escape(name)}</a>')

    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{html.escape(title)}</title>",
            f"<style>{STYLE}</style>",
            "</head>",
            "<body>",
            '<div class="page">',
            f"<header><h1>{html.escape(title)}</h1>{intro}</header>",
            "".join(lead),
            f'<div class="overview">{"".join(overview)}</div>' if overview else "",
            f'<nav class="jump">Stocks: {" ".join(jump_links)}</nav>' if len(jump_links) > 1 else "",
            f'<div class="stocks">{"".join(stocks)}</div>' if stocks else "",
            "<footer>Takeaways and things to watch, never buy or sell calls. Not investment advice.</footer>",
            "</div>",
            "</body>",
            "</html>",
            "",
        ]
    )


def write_html_report(report_path: Path) -> Path:
    """Write ``<report>.html`` next to the Markdown report and return its path."""
    report_path = Path(report_path)
    html_path = report_path.with_suffix(".html")
    html_path.write_text(render_html(report_path.read_text(encoding="utf-8")), encoding="utf-8")
    return html_path


def latest_markdown_report(output_dir: Path = OUTPUT_DIR) -> Path | None:
    reports = [p for p in Path(output_dir).glob("*.md") if p.is_file()]
    return max(reports, key=lambda p: p.stat().st_mtime, default=None)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m weekly_close.report.html",
        description="Write an HTML page for a report (default: the newest report in output/).",
    )
    parser.add_argument("report", nargs="?", type=Path, help="Markdown report to convert")
    args = parser.parse_args(argv)
    report_path = args.report or latest_markdown_report()
    if report_path is None or not Path(report_path).is_file():
        print("No report found. Generate one first.", file=sys.stderr)
        return 1
    print(write_html_report(Path(report_path)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
