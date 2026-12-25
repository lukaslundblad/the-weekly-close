"""Daily email when insiders buy shares in a stock on the watchlist.

A purchase is published within days, so a weekly report can be a week late with
it. This runs on weekday evenings, looks at the purchases Finansinspektionen
published since the last run, and emails those in the watchlist's stocks. On
all other days it sends nothing.

It does not rank purchases: testing found no factor that reliably tells good
ones from bad (``docs/insider-signals.md``). Only one insider buying for a
small amount is left out, to keep the emails few.

It remembers what it has seen in ``insider_alerts.json`` next to the
seen-news file, as hashes, so a purchase is reported once even when FI
publishes a correction or a run was missed. The first run has nothing to
compare with and counts only today's purchases as new. A stock Yahoo gives no
name for can't be matched to the register; what was new that day is kept as
unchecked for it, and counts as new once the name is there.

Stocks in Oslo, Copenhagen and Helsinki are checked against the exchange's
announcements (``nordic_insiders.py``). The numbers of all of them are
remembered, not only the watchlist's. A new announcement that can't be read,
such as a scanned form, is linked to, since it can be a purchase. Only this
email shows them: Oslo Børs allows its announcements for private use only,
and the report is published on the web.

Uses the email settings of ``email_delivery.py``. Run it with
``python -m weekly_close.insider_alert [--dry-run]``; ``--dry-run`` writes
the email to ``output/insider_alert.eml`` and remembers nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

from weekly_close import yahoo
from weekly_close.certificates import use_system_certificates
from weekly_close.email_delivery import (
    EmailConfigError,
    EmailSendError,
    EmailSettings,
    send_email,
    settings_from_env,
    web_url_from_env,
)
from weekly_close.fi_registers import (
    INSIDER_WINDOW_DAYS,
    InsiderSummary,
    Purchase,
    fetch_insider_purchases,
    summarize_purchases,
    summary_of,
)
from weekly_close.nordic_insiders import EXCHANGES, NordicInsiders, exchange_of
from weekly_close.paths import OUTPUT_DIR
from weekly_close.report.insiders import insider_buying
from weekly_close.report.model import InsiderBuying
from weekly_close.report.render import render_insider_alert_html, render_insider_alert_text
from weekly_close.seen_news import state_path as seen_news_path
from weekly_close.watchlist import Entry, load_watchlist

log = logging.getLogger(__name__)

STATE_NAME = "insider_alerts.json"
STATE_VERSION = 1
# Longer than the window, so a purchase can't leave the memory while it can still be fetched.
KEEP_DAYS = 3 * INSIDER_WINDOW_DAYS


# One insider buying for less than this in the window is left to the weekly report.
MIN_ALONE_SEK = 100_000


@dataclass(frozen=True)
class InsiderNotice:
    """An announcement of insiders' trades that only a person can read."""

    day: str  # when it was published, ISO
    source: str  # the exchange
    link: str


@dataclass(frozen=True)
class Alert:
    """One stock with a new insider purchase, or a new announcement that only a person can read."""

    ticker: str
    name: str
    buying: InsiderBuying | None
    price: float | None
    currency: str | None
    unread: tuple[InsiderNotice, ...] = ()

    @property
    def source(self) -> str:
        return self.buying.source if self.buying else self.unread[0].source


class AlertError(Exception):
    """The check could not be made; says why."""


def alert_state_path() -> Path:
    return seen_news_path().parent / STATE_NAME


def purchase_id(purchase: Purchase) -> str:
    """A short hash: the state is kept as a workflow artifact and should not list anyone's watchlist."""
    if purchase.source_id:
        return purchase.source_id  # announced abroad: the exchange's own number
    return hashlib.sha256(purchase.key.encode("utf-8")).hexdigest()[:16]


@dataclass
class State:
    """What earlier runs saw."""

    seen: dict[str, str]  # purchase id -> the day it was published
    # Place in the watchlist -> ids of purchases that were new while the stock had no name.
    # They are all of the register's new purchases and the place is a number, so the
    # artifact still says nothing about which stocks are on the watchlist.
    unchecked: dict[int, set[str]] = field(default_factory=dict)


def load_state(path: Path) -> State | None:
    """What earlier runs saw; None when there is no usable state."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != STATE_VERSION or not isinstance(data.get("seen"), dict):
        return None
    unchecked = data.get("unchecked")
    return State(
        seen={str(key): str(day) for key, day in data["seen"].items()},
        unchecked={
            int(place): {str(key) for key in ids}
            for place, ids in (unchecked.items() if isinstance(unchecked, dict) else ())
            if str(place).isdecimal() and isinstance(ids, list)
        },
    )


def save_state(path: Path, state: State, today: date) -> None:
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    kept = {key: day for key, day in state.seen.items() if day >= cutoff}
    unchecked = {str(place): sorted(ids & kept.keys()) for place, ids in state.unchecked.items()}
    data = {"version": STATE_VERSION, "seen": kept, "unchecked": {place: ids for place, ids in unchecked.items() if ids}}
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def worth_an_email(buying: InsiderBuying) -> bool:
    """Everything but one insider's small purchase; an unknown amount counts as enough."""
    return buying.cluster or buying.value_sek is None or buying.value_sek >= MIN_ALONE_SEK


def find_alerts(
    entries: list[Entry],
    purchases: list[Purchase],
    state: State | None,
    today: date,
    abroad: NordicInsiders,
) -> tuple[list[Alert], dict[int, set[str]]]:
    """The watchlist's stocks with a purchase not seen before, the most insiders first, and what is left unchecked."""

    def new_ids(place: int, published: dict[str, str], source: str = "") -> set[str]:
        """The ids not seen before; from a source never asked before, only today's."""
        if state is None or (source and not any(key.startswith(source) for key in state.seen)):
            return {key for key, day in published.items() if day == today.isoformat()}
        waiting = state.unchecked.get(place, set())
        return {key for key in published if key not in state.seen or key in waiting}

    register = {purchase_id(p): p.published for p in purchases}

    alerts = []
    unchecked: dict[int, set[str]] = {}
    unreadable: dict[int, set[str]] = {}
    for place, entry in enumerate(entries):
        info = yahoo.info(entry.ticker)
        if not (info.get("longName") or info.get("shortName")):
            info = {**yahoo.chart_info(entry.ticker), **info}
        # The same name the weekly report matches on; the watchlist's own is the fallback.
        names = [name for name in (info.get("longName"), info.get("shortName"), entry.name) if name]
        exchange = exchange_of(entry.ticker)
        if exchange is None:
            new = new_ids(place, register)
        else:
            new = new_ids(place, {a.id: a.published for a in abroad.announcements(exchange) or []}, exchange.source)
        if not names:
            unchecked[place] = new
            continue
        summary: InsiderSummary | None
        if exchange is None:
            summary = next((found for name in names if (found := summarize_purchases(purchases, name))), None)
        else:
            announced = abroad.purchases(entry.ticker, names)
            if announced is None:  # its announcements could not be read: all the new ones are tried again
                unreadable[place] = new
                continue
            summary = summary_of(announced)
        unread = () if exchange is None else tuple(
            InsiderNotice(day=item.published, source=exchange.name, link=item.link)
            for item in abroad.unread.get(entry.ticker, []) if item.id in new
        )
        fresh = summary is not None and any(purchase_id(p) in new for p in summary.purchases)
        if not fresh and not unread:
            continue
        price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
        buying = insider_buying(
            summary, today, price=price, high=info.get("fiftyTwoWeekHigh"),
            source=exchange.name if exchange else "Finansinspektionen",
        ) if fresh else None
        if buying is not None and not worth_an_email(buying):
            buying = None
        if buying is not None or unread:
            alerts.append(Alert(entry.ticker, entry.name or names[0], buying, price, info.get("currency"), unread))
    if unchecked:
        if len(unchecked) == len(entries):
            raise AlertError("no company names: Yahoo did not answer and the watchlist has none")
        log.warning(
            "%d stock(s) on the watchlist could not be checked: no company name. Trying again next run.", len(unchecked)
        )
    return sorted(alerts, key=lambda alert: (-alert.buying.people if alert.buying else 0, alert.ticker)), unchecked | unreadable


def _announced(abroad: NordicInsiders) -> dict[str, str]:
    """Every announcement on every exchange abroad, whichever the watchlist needs, so that the state does not tell."""
    return {a.id: a.published for exchange in EXCHANGES.values() for a in abroad.announcements(exchange) or []}


def build_alert_email(
    alerts: list[Alert], settings: EmailSettings, today: date, web_url: str | None = None
) -> EmailMessage:
    message = EmailMessage()
    bought = [alert for alert in alerts if alert.buying]
    named = bought or alerts
    names = ", ".join(alert.name for alert in named[:3]) + (f" and {len(named) - 3} more" if len(named) > 3 else "")
    message["Subject"] = f"{'Insiders bought shares' if bought else 'Insider announcement to read'}: {names}"
    message["From"] = settings.user
    message["To"] = ", ".join(settings.recipients)
    message.set_content(render_insider_alert_text(alerts, today, web_url))
    message.add_alternative(render_insider_alert_html(alerts, today, web_url), subtype="html")
    return message


def run(
    today: date,
    settings: EmailSettings,
    dry_run: bool = False,
    web_url: str | None = None,
    send: Callable[[EmailMessage, EmailSettings], None] = send_email,
) -> int:
    """Check, email and remember; returns how many stocks were reported.

    What was seen is stored only after the email went out, so a failed send
    is tried again on the next run.
    """
    entries = load_watchlist()
    if not entries:
        raise AlertError("the watchlist is empty")
    purchases = fetch_insider_purchases(today)
    if purchases is None:
        raise AlertError("Finansinspektionen's insider register did not answer")
    path = alert_state_path()
    state = load_state(path)
    abroad = NordicInsiders(today)
    with yahoo.run_cache():
        alerts, unchecked = find_alerts(entries, purchases, state, today, abroad)
    if alerts:
        message = build_alert_email(alerts, settings, today, web_url)
        if dry_run:
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            target = OUTPUT_DIR / "insider_alert.eml"
            target.write_bytes(bytes(message))
            print(target)
        else:
            send(message, settings)
    if not dry_run:
        # Keep the first day a purchase was seen; FI's corrections keep the same id.
        seen = {
            **{purchase_id(p): p.published for p in purchases},
            **(_announced(abroad) if any(exchange_of(entry.ticker) for entry in entries) else {}),
            **(state.seen if state else {}),
        }
        save_state(path, State(seen, unchecked), today)
    return len(alerts)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m weekly_close.insider_alert", description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="write the email to output/ instead of sending it")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    use_system_certificates()
    try:
        settings, web_url = settings_from_env(), web_url_from_env()
        if settings is None:
            if not args.dry_run:
                raise EmailConfigError("Email is not configured; see docs/insider-signals.md.")
            settings = EmailSettings(user="you@example.com", password="", recipients=("you@example.com",))
        count = run(date.today(), settings, dry_run=args.dry_run, web_url=web_url)
    except EmailSendError as exc:
        print(f"Sending the insider alert failed: {exc}", file=sys.stderr)
        return 1
    except (AlertError, EmailConfigError) as exc:
        print(f"Insider alert: {exc}", file=sys.stderr)
        return 1
    print(f"New insider purchases in {count} stock(s)." if count else "Nothing to report today.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
