"""Phone push for the week's flagged moves, through ntfy (https://ntfy.sh).

One notification per report, and only when something stands out: a stock
whose weekly move is at least ``UNUSUAL_MOVE_RATIO`` times its usual weekly
move, an insider cluster buy, or a flagged world-market move. Tapping it
opens the web edition when ``WEEKLY_CLOSE_EDITION_URL`` is set.

ntfy is free and needs no account: anyone who knows the topic name can read
and post to it, so the topic works as a password. Pick a long random one and
keep it in a GitHub secret. Off unless ``WEEKLY_CLOSE_NTFY_TOPIC`` is set.

Run it with ``python -m weekly_close.push [report.json] [--dry-run]``.
"""
from __future__ import annotations

import argparse
import logging
import math
import os
import sys
import urllib.request
from pathlib import Path
from collections.abc import Callable, Sequence

from weekly_close.report.model import WeeklyReport
from weekly_close.world import world_flag

log = logging.getLogger(__name__)

TOPIC_VARIABLE = "WEEKLY_CLOSE_NTFY_TOPIC"
SERVER_VARIABLE = "WEEKLY_CLOSE_NTFY_SERVER"
EDITION_URL_VARIABLE = "WEEKLY_CLOSE_EDITION_URL"
DEFAULT_SERVER = "https://ntfy.sh"
# A weekly move this many times the stock's usual weekly move is pushed.
UNUSUAL_MOVE_RATIO = 2.0
# ntfy shows about this many characters before it truncates; keep it short.
MAX_LINES = 6
TIMEOUT_SECONDS = 15


def alert_lines(report: WeeklyReport) -> list[str]:
    """The week's flagged moves as short lines, biggest stock move first."""
    moves = []
    for stock in report.stocks:
        week, volatility = stock.performance.one_week, stock.metrics.volatility
        if not stock.has_prices or week is None or not volatility:
            continue
        usual = volatility / math.sqrt(52)
        if usual > 0 and abs(week) >= UNUSUAL_MOVE_RATIO * usual:
            moves.append((abs(week) / usual, f"{stock.name or stock.ticker} {week * 100:+.1f}% this week, {abs(week) / usual:.1f}x its usual move"))
    lines = [text for _, text in sorted(moves, reverse=True)]
    for stock in report.stocks:
        if stock.insider_buying is not None and stock.insider_buying.new_cluster:
            lines.append(f"{stock.name or stock.ticker}: {stock.insider_buying.people} insiders bought shares")
    for move in report.world.moves:
        flag = world_flag(move, report.world.threshold)
        if flag:
            lines.append(f"{move.name}: {flag[0].lower()}{flag[1:]}")
    if len(lines) > MAX_LINES:
        lines = lines[: MAX_LINES - 1] + [f"and {len(lines) - MAX_LINES + 1} more in the report"]
    return lines


def build_message(report: WeeklyReport, click_url: str | None = None) -> tuple[dict[str, str], str] | None:
    """The notification's headers and body, or None in a quiet week."""
    lines = alert_lines(report)
    if not lines:
        return None
    headers = {
        "Title": f"The Weekly Close: week {report.week}",
        "Tags": "chart_with_upwards_trend",
        "Priority": "default",
    }
    if click_url:
        headers["Click"] = click_url
    return headers, "\n".join(lines)


def _post(url: str, body: bytes, headers: dict[str, str]) -> int:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.status


def send(
    report: WeeklyReport,
    topic: str,
    server: str = DEFAULT_SERVER,
    click_url: str | None = None,
    post: Callable[[str, bytes, dict[str, str]], int] = _post,
) -> bool:
    """Push the week's alerts; False when there was nothing to send."""
    message = build_message(report, click_url)
    if message is None:
        return False
    headers, body = message
    post(f"{server.rstrip('/')}/{topic}", body.encode("utf-8"), headers)
    return True


def main(argv: Sequence[str] | None = None, env=None) -> int:
    from weekly_close.report.html import latest_report_data

    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="python -m weekly_close.push", description=__doc__.splitlines()[0])
    parser.add_argument("report", nargs="?", type=Path, help="the report's .json (default: the newest)")
    parser.add_argument("--dry-run", action="store_true", help="print the notification instead of sending it")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    path = args.report or latest_report_data()
    if path is None or not Path(path).with_suffix(".json").is_file():
        print("No report data found. Generate a report first.", file=sys.stderr)
        return 1
    report = WeeklyReport.load(Path(path).with_suffix(".json"))
    click_url = (env.get(EDITION_URL_VARIABLE) or "").strip() or None
    if args.dry_run:
        message = build_message(report, click_url)
        print("Nothing to push this week." if message is None else "\n".join(
            [f"{key}: {value}" for key, value in message[0].items()] + ["", message[1]]
        ))
        return 0
    topic = (env.get(TOPIC_VARIABLE) or "").strip()
    if not topic:
        print(f"Set {TOPIC_VARIABLE} to push (a long random topic name).", file=sys.stderr)
        return 1
    server = (env.get(SERVER_VARIABLE) or "").strip() or DEFAULT_SERVER
    try:
        sent = send(report, topic, server, click_url)
    except OSError as exc:
        log.warning("push failed: %s", exc)
        return 1
    print("Pushed the week's alerts." if sent else "Nothing to push this week.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
