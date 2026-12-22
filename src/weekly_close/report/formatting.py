"""How numbers read in the report: shared by the Markdown and HTML renderers.

Every function takes a missing value (None, or text that isn't a number) and
returns "N/A", so templates never need to check first.
"""
from __future__ import annotations

import re


def format_fraction(value: float | None, signed: bool = False) -> str:
    """Format a value that is known to be a fraction (0.02 == 2%)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "N/A"
    return drop_zero_sign(f"{v * 100:+.2f}%") if signed else f"{v * 100:.2f}%"


def drop_zero_sign(text: str) -> str:
    """"+0.00%" and "-0 bp" as "0.00%" and "0 bp": a change that rounds to zero has no direction."""
    return text if any(digit in text for digit in "123456789") else text.lstrip("+-")


def format_count(value: float | None) -> str:
    """A whole number with thousands separators: 5000 -> "5,000"."""
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return "N/A"


def format_points(value: float | None) -> str:
    """A change between two fractions, in percentage points: 0.012 -> "+1.2 pp"."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "N/A"
    return f"{v * 100:+.1f} pp"


def format_currency(value: float | None, currency: str | None = None) -> str:
    if value is None:
        return "N/A"
    amount = f"{value:,.2f}"
    return f"{amount} {currency}" if currency else amount


def format_number(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.2f}"


def format_compact(value: float | None, unit: str | None = None) -> str:
    """Format large numbers readably: 31.8B, 620.4K."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "N/A"
    for threshold, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= threshold:
            text = f"{v / threshold:.1f}{suffix}"
            break
    else:
        text = f"{v:.0f}"
    return f"{text} {unit}" if unit else text


def format_ratio(value: float | None) -> str:
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return "N/A"


def heading_anchor(heading: str) -> str:
    """GitHub-style anchor for a Markdown heading: lower case, punctuation dropped."""
    anchor = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return anchor.replace(" ", "-")


def direction(value: float | None) -> str:
    """CSS class for a signed change: "up", "down", or "" when unknown or zero."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ""
    if v > 0:
        return "up"
    if v < 0:
        return "down"
    return ""


def text_direction(text: str) -> str:
    """Like `direction`, for a change as it is shown: "-0.3 bp" reads "0 bp", so it gets no colour."""
    text = drop_zero_sign(str(text))
    return {"+": "up", "-": "down"}.get(text[:1], "")


def format_times(value: float | None) -> str:
    """A cover ratio: 4.25 -> "4.3x"."""
    try:
        return f"{float(value):.1f}x"
    except (TypeError, ValueError):
        return "N/A"


def format_net_debt(value: float | None) -> str:
    """Net debt to EBITDA: "1.8", or "net cash" when cash exceeds debt."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "N/A"
    return "net cash" if v < 0 else f"{v:.1f}"


def format_f_score(metrics) -> str:
    """"7/9", or "6/8" when only eight of the nine checks could be made."""
    score, checks = getattr(metrics, "f_score", None), getattr(metrics, "f_score_checks", None)
    if score is None:
        return "N/A"
    return f"{score}/{checks or 9}"


def format_basis_points(value: float | None) -> str:
    """A change between two rates as basis points: 0.0025 -> "+25 bp", 0 -> "0 bp"."""
    try:
        v = round(float(value) * 10_000)
    except (TypeError, ValueError):
        return "N/A"
    return f"{v:+d} bp" if v else "0 bp"
