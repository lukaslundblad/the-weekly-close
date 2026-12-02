import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strattonoakbot.llm.client import LLMUnavailableError, _call_gemini, generate_ai_forecast
from strattonoakbot.report.builder import _parse_forecast_json

FORECAST_ARGS = (
    "AAPL",
    {"P/E": 20},
    {"today": "1%", "one_week": "2%", "six_months": "10%"},
    [{"title": "Test", "publisher": "Test"}],
    {"Institutions": "0.5"},
)


class LLMClientTests(unittest.TestCase):
    def test_generate_ai_forecast_uses_gemini_backend(self) -> None:
        # GOOGLE_API_KEY is read at import time, so patch the module constant.
        with patch("strattonoakbot.llm.client.GOOGLE_API_KEY", "test-key"):
            with patch("strattonoakbot.llm.client._call_gemini", return_value="Gemini summary") as mock_call:
                result = generate_ai_forecast(*FORECAST_ARGS)

        self.assertEqual(result, "Gemini summary")
        mock_call.assert_called_once()

    def test_generate_ai_forecast_without_key_returns_fallback_json(self) -> None:
        with patch("strattonoakbot.llm.client.GOOGLE_API_KEY", None), patch.dict(os.environ, {"LLM_MOCK": ""}):
            with patch("strattonoakbot.llm.client._call_gemini") as mock_call:
                result = generate_ai_forecast(
                    "VOLV-B.ST",
                    {"market_cap": 5e11},
                    {"today": 0.01, "one_week": 0.03, "six_months": 0.10},
                    [],
                    {},
                )

        mock_call.assert_not_called()
        data = json.loads(result)
        self.assertEqual(set(data), {"Summary", "Strengths", "Risks", "Outlook"})
        self.assertIn("positive", data["Summary"])
        self.assertIn("Large market cap", data["Strengths"])

    def test_generate_ai_forecast_falls_back_on_503(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "output" / "llm_last_error.txt"
            with patch("strattonoakbot.llm.client.LLM_ERROR_LOG", log_path), \
                    patch("strattonoakbot.llm.client.GOOGLE_API_KEY", "test-key"):
                with patch(
                    "strattonoakbot.llm.client._call_gemini",
                    side_effect=LLMUnavailableError("HTTP 503: model overloaded, high demand"),
                ):
                    result = generate_ai_forecast(*FORECAST_ARGS)

            self.assertIn("Automated fallback forecast", json.loads(result)["Summary"])
            self.assertTrue(log_path.exists())

    def test_generate_ai_forecast_falls_back_when_gemini_times_out(self) -> None:
        # Regression: a read timeout used to escape as TimeoutError and crash the whole report.
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "llm_last_error.txt"
            with patch("strattonoakbot.llm.client.LLM_ERROR_LOG", log_path), \
                    patch("strattonoakbot.llm.client.GOOGLE_API_KEY", "test-key"):
                with patch(
                    "strattonoakbot.llm.client.urllib.request.urlopen",
                    side_effect=TimeoutError("The read operation timed out"),
                ):
                    result = generate_ai_forecast(*FORECAST_ARGS)

        self.assertIn("Automated fallback forecast", json.loads(result)["Summary"])

    def test_call_gemini_wraps_connection_errors(self) -> None:
        with patch("strattonoakbot.llm.client.GOOGLE_API_KEY", "test-key"):
            with patch(
                "strattonoakbot.llm.client.urllib.request.urlopen",
                side_effect=ConnectionResetError("connection reset by peer"),
            ):
                with self.assertRaises(LLMUnavailableError):
                    _call_gemini("prompt", system_prompt="sys", max_tokens=10, temperature=0.0)

    def test_generate_ai_forecast_reraises_non_transient_errors(self) -> None:
        with patch("strattonoakbot.llm.client.GOOGLE_API_KEY", "test-key"):
            with patch(
                "strattonoakbot.llm.client._call_gemini",
                side_effect=LLMUnavailableError("HTTP 400: API key not valid"),
            ):
                with self.assertRaises(LLMUnavailableError):
                    generate_ai_forecast(*FORECAST_ARGS)


class ParseForecastJsonTests(unittest.TestCase):
    def test_parses_plain_json(self) -> None:
        self.assertEqual(_parse_forecast_json('{"Summary": "ok"}'), {"Summary": "ok"})

    def test_parses_fenced_json(self) -> None:
        text = '```json\n{"Summary": "ok", "Risks": "a. b."}\n```'
        self.assertEqual(_parse_forecast_json(text)["Risks"], "a. b.")

    def test_returns_none_for_prose(self) -> None:
        self.assertIsNone(_parse_forecast_json("Summary: things look fine."))


if __name__ == "__main__":
    unittest.main()
