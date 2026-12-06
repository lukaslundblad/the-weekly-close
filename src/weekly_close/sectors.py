"""Sector lenses: the headline numbers that P/E and EV/EBIT miss for three Swedish sectors.

- **Investment companies** (Investor, Industrivärden, Latour, ...): net asset
  value (NAV) per share, and the share price's discount or premium to it.
- **Property companies**: loan-to-value, interest coverage and long-term NAV
  per share (EPRA NRV), with the price against it.
- **Banks**: CET1 capital ratio, cost/income ratio, credit loss level and
  return on equity.

These numbers live in the quarterly report rather than Yahoo's data. The
project already extracts the report's text from Cision; a small LLM call
with a fixed JSON schema pulls the figures out, each with the sentence it
came from. A figure whose quoted sentence is not found in the report text
is dropped, so every number shown can be checked against its source.

Needs the LLM (an API key) and the report's text, so it only runs when the
AI outlook does. ``classify`` and ``validated_figures`` are pure.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from weekly_close.llm import cache as answer_cache
from weekly_close.llm.client import LLMUnavailableError, _complete, is_llm_enabled
from weekly_close.report.model import LensFigure, SectorLens

log = logging.getLogger(__name__)

# Swedish investment companies by ticker stem (share classes vary): Yahoo
# files them under "Asset Management" with ordinary fund managers.
INVESTMENT_COMPANIES = ("INVE", "INDU", "LATO", "KINV", "LUND", "SVOL", "BURE", "CRED", "ORES", "VNV", "LINC")


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    unit: str  # "currency" (per share), "percent" (stored as a fraction) or "times"


LENS_FIELDS: dict[str, tuple[Field, ...]] = {
    "investment": (Field("nav_per_share", "Net asset value per share", "currency"),),
    "property": (
        Field("loan_to_value", "Loan-to-value", "percent"),
        Field("interest_coverage", "Interest coverage", "times"),
        Field("nav_per_share", "Long-term net asset value per share (EPRA NRV)", "currency"),
    ),
    "bank": (
        Field("cet1_ratio", "CET1 capital ratio", "percent"),
        Field("cost_income_ratio", "Cost/income ratio", "percent"),
        Field("credit_loss_ratio", "Credit loss level", "percent"),
        Field("return_on_equity", "Return on equity", "percent"),
    ),
}
LENS_NAMES = {"investment": "investment company", "property": "property company", "bank": "bank"}

# Report text sent to the model: interim reports put the key figures first.
MAX_TEXT_CHARS = 12_000

SYSTEM_PROMPT = (
    "You extract reported figures from a company's interim or year-end report. Use only the text "
    "given. For each requested figure, return the value exactly as reported for the latest period "
    "(percentages as percent numbers, e.g. 13.2 for 13.2%) and copy, word for word, the sentence or "
    "table line it comes from. If a figure is not in the text, return null for both. Never estimate."
)


def classify(ticker: str, sector: str | None, industry: str | None) -> str | None:
    """"investment", "property", "bank", or None for every other company."""
    stem = ticker.upper().split(".")[0].split("-")[0]
    if stem in INVESTMENT_COMPANIES:
        return "investment"
    text = f"{sector or ''} {industry or ''}".lower()
    if "bank" in text:
        return "bank"
    if "real estate" in text or "reit" in text:
        return "property"
    return None


def schema_for(kind: str) -> dict[str, Any]:
    properties = {}
    for item in LENS_FIELDS[kind]:
        properties[item.key] = {
            "type": "object",
            "properties": {"value": {"type": ["number", "null"]}, "quote": {"type": ["string", "null"]}},
            "required": ["value", "quote"],
        }
    return {"type": "object", "properties": properties, "required": list(properties)}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def validated_figures(kind: str, answer: dict, source_text: str) -> list[LensFigure]:
    """The figures whose quote really appears in the source text; values in report units.

    Percentages become fractions (13.2 -> 0.132), as everywhere in the report.
    """
    haystack = _normalize(source_text)
    figures = []
    for item in LENS_FIELDS[kind]:
        entry = answer.get(item.key) if isinstance(answer, dict) else None
        if not isinstance(entry, dict):
            continue
        value, quote = entry.get("value"), entry.get("quote")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not isinstance(quote, str):
            continue
        if not quote.strip() or _normalize(quote) not in haystack:
            log.info("dropping %s: its quote is not in the report text", item.key)
            continue
        figures.append(LensFigure(
            key=item.key,
            label=item.label,
            unit=item.unit,
            value=float(value) / 100 if item.unit == "percent" else float(value),
            quote=quote.strip(),
        ))
    return figures


def price_to_nav(figures: list[LensFigure], price: float | None) -> float | None:
    """Price over NAV per share minus one: negative is a discount, positive a premium."""
    nav = next((f.value for f in figures if f.key == "nav_per_share"), None)
    if nav is None or not nav or price is None:
        return None
    return price / nav - 1


def extract_lens(
    kind: str,
    company: str,
    report_title: str,
    report_day: str,
    text: str,
    price: float | None,
    cache_path: Path | None = None,
) -> SectorLens | None:
    """The sector lens from one report's text; None when the LLM is off, fails or finds nothing."""
    if not is_llm_enabled() or not text:
        return None
    wanted = "\n".join(f"- {item.key}: {item.label}" for item in LENS_FIELDS[kind])
    prompt = (
        f"Company: {company} ({LENS_NAMES[kind]})\nReport: {report_title}\n\n"
        f"Figures to extract:\n{wanted}\n\nReport text:\n{text[:MAX_TEXT_CHARS]}"
    )
    answer = answer_cache.get_cached(prompt, cache_path) if cache_path else None
    if answer is None:
        try:
            answer = _complete(
                prompt, system_prompt=SYSTEM_PROMPT, max_tokens=800, temperature=0.0,
                response_schema=schema_for(kind),
            )
        except LLMUnavailableError as exc:
            log.warning("%s: sector lens unavailable: %s", company, str(exc)[:200])
            return None
    try:
        data = json.loads(answer)
    except (TypeError, ValueError):
        log.warning("%s: sector lens answer was not JSON", company)
        return None
    figures = validated_figures(kind, data, text)
    if cache_path is not None:
        answer_cache.store(prompt, answer, cache_path)
    if not figures:
        return None
    return SectorLens(
        kind=kind,
        source_title=report_title,
        source_day=report_day,
        figures=figures,
        price_to_nav=price_to_nav(figures, price),
    )
