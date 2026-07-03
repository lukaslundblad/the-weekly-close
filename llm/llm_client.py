from __future__ import annotations
import json
import os
import urllib.error
import urllib.request
from typing import Any

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")


def is_llm_enabled() -> bool:
    return bool(GOOGLE_API_KEY)


class LLMUnavailableError(RuntimeError):
    pass


def generate_ai_forecast(
    ticker: str,
    metrics: dict[str, Any],
    performance: dict[str, Any],
    news: list[dict[str, Any]],
    ownership: dict[str, Any],
    prior_texts: list[str] | None = None,
) -> str:
    prompt = _build_forecast_prompt(ticker, metrics, performance, news, ownership, prior_texts=prior_texts)
    return _call_gemini(
        prompt,
        system_prompt="You are a helpful financial research assistant.",
        max_tokens=350,
        temperature=0.7,
    )


def answer_question(question: str, context: str) -> str:
    prompt = (
        "Use the following report context to answer the user question. "
        "If the answer is not in the context, say you cannot answer it based on the provided data.\n\n"
        f"Report context:\n{context}\n\n"
        f"Question: {question}"
    )
    return _call_gemini(
        prompt,
        system_prompt="You are an accurate analyst who answers questions about financial reports.",
        max_tokens=250,
        temperature=0.3,
    )


def _call_gemini(prompt: str, *, system_prompt: str, max_tokens: int, temperature: float) -> str:
    if not is_llm_enabled():
        raise LLMUnavailableError("Google AI Studio API key not configured")

    # Vi bakar in systeminstruktionen som en "user"-roll först i konversationen.
    # Detta är 100% kompatibelt med alla Gemini-endpoints och modeller.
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
        "gemini-3.1-flash-lite:generateContent?key="
        f"{GOOGLE_API_KEY}"
    )

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise LLMUnavailableError(detail or str(exc)) from exc
    except urllib.error.URLError as exc:
        raise LLMUnavailableError(str(exc.reason)) from exc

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
        "Use the facts below and write in Swedish.",
        "Include sections: Summary, Strengths, Risks, and Outlook.",
        "Write clearly and concisely. Do not provide investment advice.",
        "",
        "Performance:",
        f"- Today: {performance.get('today')}",
        f"- 1 week: {performance.get('one_week')}",
        f"- 6 months: {performance.get('six_months')}",
        "",
        "Metrics:",
    ]

    for key, value in metrics.items():
        lines.append(f"- {key}: {value}")

    lines.append("")
    lines.append("Ownership:")
    for key, value in ownership.items():
        lines.append(f"- {key}: {value}")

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
            snippet = (txt[:1500] + '...') if len(txt) > 1500 else txt
            lines.append(f"--- Document {i} ---")
            lines.append(snippet)

    lines.append("")
    lines.append("If data is missing, note it as unavailable.")
    return "\n".join(lines)
