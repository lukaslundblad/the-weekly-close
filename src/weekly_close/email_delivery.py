"""Email a generated report through an SMTP account (Gmail by default).

Settings come from environment variables, never from the repository:

- ``WEEKLY_CLOSE_SMTP_USER``: the sending account, e.g. ``name@gmail.com``.
- ``WEEKLY_CLOSE_SMTP_PASSWORD``: for Gmail, an app password (Google account >
  Security > App passwords), not the normal account password.
- ``WEEKLY_CLOSE_EMAIL_TO``: one or more recipients, separated by commas.
- ``WEEKLY_CLOSE_SMTP_HOST`` / ``WEEKLY_CLOSE_SMTP_PORT``: optional, default
  ``smtp.gmail.com`` and ``465`` (SMTP over SSL).
- ``WEEKLY_CLOSE_WEB_URL``: optional, the web edition's address (the site's
  root, e.g. ``https://weekly-close.pages.dev``). The email links to the
  week's page under it, ``<root>/YYYY-WW/``.

The email is a short teaser built from the report's data (the ``.json`` next
to the report): the two-minute summary, the at-a-glance table and what is
coming up, as phone-friendly HTML with a plain-text version. With a web
edition address it links there and attaches nothing; without one it attaches
the Markdown report and its charts. A report without a ``.json`` (older runs)
is sent as plain text, as before.

Run it with ``python -m weekly_close.email_delivery [report.md] [--dry-run]``.
``--dry-run`` writes the email to ``output/`` as an ``.eml`` file instead of
sending it, so the message can be checked without any account.
"""
from __future__ import annotations

import argparse
import mimetypes
import os
import re
import smtplib
import ssl
import sys
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from collections.abc import Callable, Mapping, Sequence

from weekly_close.paths import OUTPUT_DIR
from weekly_close.report.model import WeeklyReport
from weekly_close.report.render import render_email_html, render_email_text

DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 465
SUBJECT_PREFIX = "The Weekly Close"
_REQUIRED_VARIABLES = (
    "WEEKLY_CLOSE_SMTP_USER",
    "WEEKLY_CLOSE_SMTP_PASSWORD",
    "WEEKLY_CLOSE_EMAIL_TO",
)
# Markdown image, e.g. ![SWEC-B.ST chart](graphs/SWEC-B.ST_last_6d.png)
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
WEB_URL_VARIABLE = "WEEKLY_CLOSE_WEB_URL"


class EmailConfigError(ValueError):
    """The email settings are incomplete or invalid."""


class EmailSendError(Exception):
    """Sending failed; says at which step and why."""

    def __init__(self, step: str, cause: BaseException):
        self.step = step
        self.cause = cause
        detail = f"{type(cause).__name__}: {cause}"
        if step.startswith("logging in") and "gmail.com" in step:
            detail += (
                ". For Gmail, WEEKLY_CLOSE_SMTP_USER must be the full address and"
                " WEEKLY_CLOSE_SMTP_PASSWORD a 16-character app password"
            )
        super().__init__(f"while {step} ({detail})")


@dataclass(frozen=True)
class EmailSettings:
    user: str
    password: str
    recipients: tuple[str, ...]
    host: str = DEFAULT_SMTP_HOST
    port: int = DEFAULT_SMTP_PORT

    def __repr__(self) -> str:  # Never print the password in logs or tracebacks.
        return (
            f"EmailSettings(user={self.user!r}, recipients={self.recipients!r}, "
            f"host={self.host!r}, port={self.port!r})"
        )


def settings_from_env(env: Mapping[str, str] | None = None) -> EmailSettings | None:
    """Read the settings; ``None`` when email is not set up at all.

    Raises ``EmailConfigError`` when only some of the variables are set, so a
    typo is reported instead of silently skipping the email.
    """
    env = os.environ if env is None else env
    values = {name: (env.get(name) or "").strip() for name in _REQUIRED_VARIABLES}
    if not any(values.values()):
        return None
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise EmailConfigError(f"Email is partly configured; missing: {', '.join(missing)}")

    recipients = tuple(r.strip() for r in values["WEEKLY_CLOSE_EMAIL_TO"].split(",") if r.strip())
    if not recipients:
        raise EmailConfigError("WEEKLY_CLOSE_EMAIL_TO has no recipient")

    port_text = (env.get("WEEKLY_CLOSE_SMTP_PORT") or "").strip()
    try:
        port = int(port_text) if port_text else DEFAULT_SMTP_PORT
    except ValueError:
        raise EmailConfigError(f"WEEKLY_CLOSE_SMTP_PORT is not a number: {port_text!r}") from None

    return EmailSettings(
        user=values["WEEKLY_CLOSE_SMTP_USER"],
        password=values["WEEKLY_CLOSE_SMTP_PASSWORD"],
        recipients=recipients,
        host=(env.get("WEEKLY_CLOSE_SMTP_HOST") or "").strip() or DEFAULT_SMTP_HOST,
        port=port,
    )


def web_url_from_env(env: Mapping[str, str] | None = None) -> str | None:
    """The web edition's root address, or ``None`` when not set.

    Raises ``EmailConfigError`` for anything that isn't an http(s) address,
    so a typo doesn't send a broken link.
    """
    env = os.environ if env is None else env
    url = (env.get(WEB_URL_VARIABLE) or "").strip()
    if not url:
        return None
    if not re.match(r"^https?://[^\s/]+", url):
        raise EmailConfigError(f"{WEB_URL_VARIABLE} is not an http(s) address: {url!r}")
    return url


def edition_url(web_url: str, report: WeeklyReport) -> str:
    """The week's page in the web edition: ``<root>/YYYY-WW/``."""
    return f"{web_url.rstrip('/')}/{report.week_year:04d}-{report.week:02d}/"


def report_date(report_path: Path) -> date | None:
    """The date in a report file name, e.g. ``weekly_close_2026-12-04_...md``."""
    match = _DATE_RE.search(report_path.name)
    if not match:
        return None
    try:
        return date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def email_subject(report_path: Path) -> str:
    day = report_date(report_path)
    if day is None:
        return SUBJECT_PREFIX
    week = day.isocalendar().week
    return f"{SUBJECT_PREFIX}, week {week} ({day.isoformat()})"


def _plain_text_body(markdown: str) -> tuple[str, list[str]]:
    """Report text for the email body, with charts replaced by a short note.

    Returns the text and the chart paths (relative to the report) it mentioned.
    """
    charts: list[str] = []

    def replace(match: re.Match[str]) -> str:
        charts.append(match.group(2))
        label = match.group(1) or Path(match.group(2)).name
        return f"[Chart attached: {label}]"

    return _IMAGE_RE.sub(replace, markdown), charts


def build_report_email(
    report_path: Path, settings: EmailSettings, web_url: str | None = None
) -> EmailMessage:
    """The report as an email: the HTML teaser when the report's data exists.

    ``web_url`` is the web edition's root; when set, the teaser links to the
    week's page and nothing is attached.
    """
    report_path = Path(report_path)
    markdown_path = report_path.with_suffix(".md")
    data_path = report_path.with_suffix(".json")

    message = EmailMessage()
    message["Subject"] = email_subject(report_path)
    message["From"] = settings.user
    message["To"] = ", ".join(settings.recipients)

    if not data_path.is_file():
        markdown = markdown_path.read_text(encoding="utf-8")
        body, charts = _plain_text_body(markdown)
        message.set_content(body)
        _attach_report(message, markdown_path, markdown, charts)
        return message

    report = WeeklyReport.load(data_path)
    link = edition_url(web_url, report) if web_url else None
    message.set_content(render_email_text(report, link))
    message.add_alternative(render_email_html(report, link), subtype="html")
    if link is None and markdown_path.is_file():
        markdown = markdown_path.read_text(encoding="utf-8")
        _, charts = _plain_text_body(markdown)
        _attach_report(message, markdown_path, markdown, charts)
    return message


def _attach_report(message: EmailMessage, markdown_path: Path, markdown: str, charts: list[str]) -> None:
    """Attach the Markdown report and each chart it shows, once."""
    message.add_attachment(
        markdown.encode("utf-8"),
        maintype="text",
        subtype="markdown",
        filename=markdown_path.name,
    )
    attached: set[Path] = set()
    for relative in charts:
        chart = (markdown_path.parent / relative).resolve()
        if chart in attached or not chart.is_file():
            continue
        attached.add(chart)
        mime, _ = mimetypes.guess_type(chart.name)
        maintype, subtype = (mime or "application/octet-stream").split("/", 1)
        message.add_attachment(chart.read_bytes(), maintype=maintype, subtype=subtype, filename=chart.name)


def send_email(
    message: EmailMessage,
    settings: EmailSettings,
    smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP_SSL,
) -> None:
    """Send over SMTP with SSL (Gmail: port 465).

    Raises ``EmailSendError`` naming the step that failed (connecting, logging
    in or sending), since SMTP errors such as "Connection unexpectedly closed"
    don't say which.
    """
    context = ssl.create_default_context()
    step = f"connecting to {settings.host}:{settings.port}"
    try:
        with smtp_factory(settings.host, settings.port, context=context, timeout=30) as smtp:
            step = f"logging in to {settings.host}"
            smtp.login(settings.user, settings.password)
            step = "sending the message"
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailSendError(step, exc) from exc


def latest_report(output_dir: Path = OUTPUT_DIR) -> Path | None:
    """The newest Markdown report in the output folder."""
    reports = [p for p in Path(output_dir).glob("*.md") if p.is_file()]
    return max(reports, key=lambda p: p.stat().st_mtime, default=None)


def write_eml(message: EmailMessage, report_path: Path) -> Path:
    """Save the message next to the report, for checking it without sending."""
    eml_path = Path(report_path).with_suffix(".eml")
    eml_path.write_bytes(bytes(message))
    return eml_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m weekly_close.email_delivery",
        description="Email a report (default: the newest report in output/).",
    )
    parser.add_argument("report", nargs="?", type=Path, help="report to send (its .md or .json file)")
    parser.add_argument(
        "--web-url",
        help=f"the web edition's root address to link to (default: ${WEB_URL_VARIABLE})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="write the email to an .eml file next to the report instead of sending it",
    )
    args = parser.parse_args(argv)

    report_path = args.report or latest_report()
    if report_path is None or not Path(report_path).is_file():
        print("No report found. Generate one first.", file=sys.stderr)
        return 1

    try:
        settings = settings_from_env()
        web_url = web_url_from_env({WEB_URL_VARIABLE: args.web_url} if args.web_url else None)
    except EmailConfigError as exc:
        print(exc, file=sys.stderr)
        return 1
    if settings is None:
        if not args.dry_run:
            print(
                "Email is not configured. Set " + ", ".join(_REQUIRED_VARIABLES) + ".",
                file=sys.stderr,
            )
            return 1
        settings = EmailSettings(user="you@example.com", password="", recipients=("you@example.com",))

    message = build_report_email(Path(report_path), settings, web_url)
    if args.dry_run:
        print(write_eml(message, Path(report_path)))
        return 0

    try:
        send_email(message, settings)
    except EmailSendError as exc:
        print(f"Sending failed: {exc}", file=sys.stderr)
        return 1
    print(f"Sent {Path(report_path).name} to {', '.join(settings.recipients)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
