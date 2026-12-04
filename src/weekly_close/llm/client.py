"""LLM client: forecast and Q&A prompts, with deterministic fallbacks.

The provider is a setting, ``LLM_PROVIDER``:

- ``gemini`` (default): Google's Gemini free tier; needs ``GOOGLE_API_KEY``
  or ``GEMINI_API_KEY``.
- ``none``: never call an LLM; forecasts use the rule-based fallback.

Each provider implements the small `LLMProvider` interface, so another free
provider can be added without touching the prompt or fallback code.
"""
from __future__ import annotations
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from weekly_close.llm import cache as answer_cache
from weekly_close.paths import LLM_ERROR_LOG

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")

DEFAULT_PROVIDER = "gemini"
PROVIDERS = ("gemini", "none")

# One retry when Gemini says it is busy, after a short pause.
_RETRY_DELAY_SECONDS = 5
_BUSY_ERROR_MARKERS = ("503", "unavailable", "high demand", "overloaded")


class LLMUnavailableError(RuntimeError):
    pass


class LLMProvider(Protocol):
    """What the rest of the app needs from an LLM."""

    name: str

    def complete(self, prompt: str, *, system_prompt: str, max_tokens: int, temperature: float) -> str:
        """Return the model's text for `prompt`; raise LLMUnavailableError on failure."""
        ...


class GeminiProvider:
    name = "gemini"

    def complete(self, prompt: str, *, system_prompt: str, max_tokens: int, temperature: float) -> str:
        try:
            return _call_gemini(prompt, system_prompt=system_prompt, max_tokens=max_tokens, temperature=temperature)
        except LLMUnavailableError as exc:
            if not _is_busy_error(exc):
                raise
            # The free tier is often briefly overloaded; one retry usually gets through.
            time.sleep(_RETRY_DELAY_SECONDS)
            return _call_gemini(prompt, system_prompt=system_prompt, max_tokens=max_tokens, temperature=temperature)


def _is_busy_error(error: Exception) -> bool:
    message = str(error).lower()
    return any(marker in message for marker in _BUSY_ERROR_MARKERS)


def provider_name() -> str:
    """The configured provider (``LLM_PROVIDER``); an unknown value counts as "none"."""
    name = (os.getenv("LLM_PROVIDER") or DEFAULT_PROVIDER).strip().lower()
    if name not in PROVIDERS:
        print(
            f"Warning: unknown LLM_PROVIDER {name!r}; expected one of {', '.join(PROVIDERS)}. "
            "Using the rule-based fallback.",
            file=sys.stderr,
        )
        return "none"
    return name


def get_provider() -> LLMProvider | None:
    """The provider to call, or None when no LLM is configured or wanted."""
    if provider_name() == "gemini" and GOOGLE_API_KEY:
        return GeminiProvider()
    return None


def is_llm_enabled() -> bool:
    return get_provider() is not None


def _complete(prompt: str, *, system_prompt: str, max_tokens: int, temperature: float) -> str:
    provider = get_provider()
    if provider is None:
        raise LLMUnavailableError("No LLM provider configured (set GOOGLE_API_KEY, or LLM_PROVIDER)")
    return provider.complete(prompt, system_prompt=system_prompt, max_tokens=max_tokens, temperature=temperature)


def generate_ai_forecast(
    ticker: str,
    metrics: dict[str, Any],
    performance: dict[str, Any],
    news: list[dict[str, Any]],
    ownership: dict[str, Any],
    prior_texts: list[str] | None = None,
    cache_path: Path | None = None,
) -> str:
    """Forecast as a JSON string. With ``cache_path``, an answer to the exact
    same prompt from the last 24 hours is reused instead of calling the model.
    """
    # Without an LLM, first respect an explicit developer mock (LLM_MOCK=1).
    if not is_llm_enabled() and os.getenv("LLM_MOCK") == "1":
        return json.dumps(
            {
                "Summary": f"{ticker} recent momentum mixed; limited new high-signal news.",
                "Strengths": "Solid balance sheet and resilient margins.",
                "Risks": "Revenue cyclicality may pressure near-term results. Dependence on a few large clients raises concentration risk.",
                "Outlook": "Neutral-to-moderate upside if market conditions stabilize.",
            }
        )

    # No API key and no explicit mock: generate a deterministic, rule-based forecast
    # so reports remain useful even without external LLM access.
    if not is_llm_enabled():
        reason = (
            "because the LLM is turned off (LLM_PROVIDER=none)"
            if provider_name() == "none"
            else "until an LLM key is configured"
        )
        return _fallback_forecast(ticker, metrics, performance, reason=reason)

    prompt = _build_forecast_prompt(ticker, metrics, performance, news, ownership, prior_texts=prior_texts)

    if cache_path is not None:
        cached = answer_cache.get_cached(prompt, cache_path)
        if cached is not None:
            return cached

    try:
        answer = _complete(
            prompt,
            system_prompt="You are a helpful financial research assistant.",
            # Increase allowed output tokens so the model can produce full sections.
            max_tokens=1200,
            temperature=0.7,
        )
        if cache_path is not None:
            answer_cache.store(prompt, answer, cache_path)
        return answer
    except LLMUnavailableError as e:
        # If the model is temporarily unavailable (503 / high demand), fall back
        # to a deterministic local forecast so reports remain useful.
        msg = str(e).lower()
        if any(marker in msg for marker in _TRANSIENT_ERROR_MARKERS):
            _log_llm_error(e)
            return _fallback_forecast(
                ticker, metrics, performance, reason="until the LLM service is available"
            )
        raise


_TRANSIENT_ERROR_MARKERS = (
    "503",
    "unavailable",
    "high demand",
    "overloaded",
    "timed out",
    "connection error",
)

# Full forecasts can take a while on the free tier when it is busy.
_REQUEST_TIMEOUT_SECONDS = 60

# Performance values from summarize_performance are fractions (0.02 == 2%).
_MOMENTUM_THRESHOLD = 0.02
_LARGE_CAP_THRESHOLD = 10_000_000_000


def _fallback_forecast(
    ticker: str,
    metrics: dict[str, Any],
    performance: dict[str, Any],
    *,
    reason: str,
) -> str:
    """Rule-based forecast in the same JSON shape the LLM is asked to return."""
    try:
        today = float(performance.get("today") or 0)
        one_week = float(performance.get("one_week") or 0)
        six_months = float(performance.get("six_months") or 0)
        perf_score = today + one_week * 0.5 + six_months * 0.2
    except (TypeError, ValueError):
        perf_score = 0.0

    strengths: list[str] = []
    risks: list[str] = []

    market_cap = metrics.get("market_cap") or metrics.get("marketCap") or 0
    try:
        if float(market_cap) > _LARGE_CAP_THRESHOLD:
            strengths.append("Large market cap provides stability.")
    except (TypeError, ValueError):
        pass

    if perf_score > _MOMENTUM_THRESHOLD:
        direction = "positive"
        strengths.append("Recent positive price momentum.")
    elif perf_score < -_MOMENTUM_THRESHOLD:
        direction = "negative"
        risks.append("Negative recent momentum; monitor for continued weakness.")
    else:
        direction = "neutral"

    if not strengths:
        strengths.append("No clear positive signals from recent data.")
    if not risks:
        risks.append("Limited data or headwinds may affect near-term performance.")

    return json.dumps(
        {
            "Summary": f"Automated fallback forecast for {ticker}: {direction} momentum detected.",
            "Strengths": " ".join(strengths),
            "Risks": " ".join(risks),
            "Outlook": f"This is an automated, non-LLM summary intended as a placeholder {reason}.",
        }
    )


def _log_llm_error(error: Exception) -> None:
    """Append the error to the LLM error log for later diagnosis (best effort)."""
    from datetime import datetime, timezone

    try:
        LLM_ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LLM_ERROR_LOG, "a", encoding="utf-8") as fh:
            fh.write(f"Timestamp: {datetime.now(timezone.utc).isoformat()}\n")
            fh.write(str(error)[:10000] + "\n")
    except OSError:
        pass


def answer_question(question: str, context: str) -> str:
    prompt = (
        "Use the following report context to answer the user question. "
        "If the answer is not in the context, say you cannot answer it based on the provided data.\n\n"
        f"Report context:\n{context}\n\n"
        f"Question: {question}"
    )
    return _complete(
        prompt,
        system_prompt="You are an accurate analyst who answers questions about financial reports.",
        # 250 tokens cut answers off mid-sentence.
        max_tokens=1200,
        temperature=0.3,
    )


def _call_gemini(prompt: str, *, system_prompt: str, max_tokens: int, temperature: float) -> str:
    if not GOOGLE_API_KEY:
        raise LLMUnavailableError("Google AI Studio API key not configured")

    # We include the system instruction as a "user" role first in the conversation.
    # This is fully compatible with all Gemini endpoints and models.
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": f"Instruction: {system_prompt}\n\nTask: {prompt}"
                    }
                ]
            }
        ],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": temperature,
        },
    }

    url = (
        "https://generativelanguage.googleapis.com/v1/models/"
        "gemini-3.1-flash-lite:generateContent"
    )

    # The key goes in a header, not the URL, so it cannot leak into error
    # messages, logs or proxy access logs that record URLs.
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": GOOGLE_API_KEY},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=_REQUEST_TIMEOUT_SECONDS) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise LLMUnavailableError(detail or str(exc)) from exc
    except urllib.error.URLError as exc:
        raise LLMUnavailableError(str(exc.reason)) from exc
    except TimeoutError as exc:
        # Raised while reading the response (the server accepted the request but never answered).
        raise LLMUnavailableError(
            f"Gemini request timed out after {_REQUEST_TIMEOUT_SECONDS}s"
        ) from exc
    except OSError as exc:
        # Other network failures, e.g. the connection being reset mid-response.
        raise LLMUnavailableError(f"Gemini connection error: {exc}") from exc

    try:
        candidates = data["candidates"]
        text_parts = candidates[0]["content"]["parts"]
        content = "".join(part.get("text", "") for part in text_parts)
        return content.strip()
    except (KeyError, IndexError, TypeError):
        raise LLMUnavailableError("No response received from Google AI Studio") from None

def _build_forecast_prompt(
    ticker: str,
    metrics: dict[str, Any],
    performance: dict[str, Any],
    news: list[dict[str, Any]],
    ownership: dict[str, Any],
    prior_texts: list[str] | None = None,
) -> str:
    lines = [
        f"Generate a short investment research-style summary for {ticker}.",
        "Use the facts below and write in English.",
        "Include sections: Summary, Strengths, Risks, and Outlook.",
        "Write clearly and concisely. Do not provide investment advice.",
        "",
        "Share price change:",
        f"- Last trading day: {_prompt_percent(performance.get('today'), signed=True)}",
        f"- 1 week: {_prompt_percent(performance.get('one_week'), signed=True)}",
        f"- 6 months: {_prompt_percent(performance.get('six_months'), signed=True)}",
        "",
        "Metrics:",
    ]
    lines.extend(_prompt_metric_lines(metrics))

    lines.append("")
    lines.append("Ownership:")
    lines.extend(_prompt_ownership_lines(ownership))

    if news:
        lines.append("")
        lines.append("Recent news headlines:")
        for item in news[:3]:
            title = item.get("title") or "No title"
            publisher = item.get("publisher") or "unknown"
            lines.append(f"- {title} ({publisher})")

    # Include prior texts (e.g. press releases or previous reports) if provided.
    if prior_texts:
        lines.append("")
        lines.append("Prior reports / press releases (most relevant excerpts):")
        for i, txt in enumerate(prior_texts[:3], 1):
            # keep snippets short to avoid token overflow
            snippet = (txt[:800] + '...') if len(txt) > 800 else txt
            lines.append(f"--- Document {i} ---")
            lines.append(snippet)

    lines.append("")
    lines.append("If data is missing, note it as unavailable.")
    lines.append("")
    lines.append("Return the output as a JSON object with the following keys: Summary, Strengths, Risks, Outlook.")
    lines.append("Each value should be a short plain-text string. Ensure the 'Risks' value contains at least two concise sentences.")
    lines.append("Return only valid JSON — do not include explanatory text outside the JSON object.")
    return "\n".join(lines)


# The prompt states every number with its unit. Raw values such as
# "one_week: 0.0035" or "market_cap: 52235415552" leave the model to guess
# whether 0.0035 means 0.35% or 0.0035%, and it guesses wrong.
_UNAVAILABLE = "unavailable"


def _as_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN


def _prompt_percent(fraction: Any, signed: bool = False) -> str:
    """A fraction (0.02) as a percentage ("2.00%")."""
    number = _as_float(fraction)
    if number is None:
        return _UNAVAILABLE
    return f"{number * 100:+.2f}%" if signed else f"{number * 100:.2f}%"


def _prompt_number(value: Any, decimals: int = 2, unit: str | None = None) -> str:
    number = _as_float(value)
    if number is None:
        return _UNAVAILABLE
    text = f"{number:,.{decimals}f}"
    return f"{text} {unit}" if unit else text


def _prompt_compact(value: Any, unit: str | None = None) -> str:
    """Large numbers in words a model reads reliably: "52.2 billion SEK"."""
    number = _as_float(value)
    if number is None:
        return _UNAVAILABLE
    for threshold, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if abs(number) >= threshold:
            text = f"{number / threshold:.1f} {word}"
            break
    else:
        text = f"{number:,.0f}"
    return f"{text} {unit}" if unit else text


def _prompt_metric_lines(metrics: dict[str, Any]) -> list[str]:
    currency = metrics.get("currency")
    known = {
        "pe_ratio": ("P/E ratio (trailing)", lambda v: _prompt_number(v)),
        "forward_pe": ("P/E ratio (forward)", lambda v: _prompt_number(v)),
        "peg_ratio": ("PEG ratio", lambda v: _prompt_number(v)),
        "eps": ("Earnings per share (trailing 12 months)", lambda v: _prompt_number(v, unit=currency)),
        "dividend_yield": ("Dividend yield", lambda v: _prompt_percent(v)),
        "market_cap": ("Market capitalisation", lambda v: _prompt_compact(v, currency)),
        "beta": ("Beta", lambda v: _prompt_number(v)),
        "fifty_two_week_low": ("52-week low", lambda v: _prompt_number(v, unit=currency)),
        "fifty_two_week_high": ("52-week high", lambda v: _prompt_number(v, unit=currency)),
        "average_volume": ("Average daily volume", lambda v: _prompt_compact(v, "shares")),
    }
    lines = []
    for key, value in metrics.items():
        if key == "currency":
            continue
        label, formatter = known.get(key, (key, lambda v: _UNAVAILABLE if v is None else str(v)))
        lines.append(f"- {label}: {formatter(value)}")
    if currency:
        lines.append(f"- Trading currency: {currency}")
    return lines


def _prompt_ownership_lines(ownership: dict[str, Any]) -> list[str]:
    lines = [
        f"- Held by institutions: {_prompt_percent(ownership.get('institutional_percent'))}",
        f"- Held by insiders: {_prompt_percent(ownership.get('insider_percent'))}",
    ]
    major = ownership.get("major_holders")
    if major not in (None, "", "N/A", []):
        lines.append(f"- Major holders: {major}")
    return lines
