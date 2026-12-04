import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

from weekly_close.llm.client import (
    LLMUnavailableError,
    _call_gemini,
    answer_question,
    generate_ai_forecast,
    get_provider,
    is_llm_enabled,
)
from weekly_close.report.builder import _parse_forecast_json

FORECAST_ARGS = (
    "AAPL",
    {"P/E": 20},
    {"today": "1%", "one_week": "2%", "six_months": "10%"},
    [{"title": "Test", "publisher": "Test"}],
    {"Institutions": "0.5"},
)


class LLMClientTests(unittest.TestCase):
    def setUp(self) -> None:
        # Default provider, whatever the developer's shell has set.
        env = patch.dict(os.environ, {"LLM_PROVIDER": ""})
        env.start()
        self.addCleanup(env.stop)
        # The busy-error retry waits a few seconds; tests should not.
        sleep = patch("weekly_close.llm.client.time.sleep")
        self.sleep_mock = sleep.start()
        self.addCleanup(sleep.stop)

    def test_generate_ai_forecast_uses_gemini_backend(self) -> None:
        # GOOGLE_API_KEY is read at import time, so patch the module constant.
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"):
            with patch("weekly_close.llm.client._call_gemini", return_value="Gemini summary") as mock_call:
                result = generate_ai_forecast(*FORECAST_ARGS)

        self.assertEqual(result, "Gemini summary")
        mock_call.assert_called_once()

    def test_generate_ai_forecast_without_key_returns_fallback_json(self) -> None:
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", None), patch.dict(os.environ, {"LLM_MOCK": ""}):
            with patch("weekly_close.llm.client._call_gemini") as mock_call:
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
            with patch("weekly_close.llm.client.LLM_ERROR_LOG", log_path), \
                    patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"):
                with patch(
                    "weekly_close.llm.client._call_gemini",
                    side_effect=LLMUnavailableError("HTTP 503: model overloaded, high demand"),
                ) as mock_call:
                    result = generate_ai_forecast(*FORECAST_ARGS)

            self.assertIn("Automated fallback forecast", json.loads(result)["Summary"])
            self.assertTrue(log_path.exists())
            # Tried once, retried once, then fell back.
            self.assertEqual(mock_call.call_count, 2)

    def test_generate_ai_forecast_falls_back_when_gemini_times_out(self) -> None:
        # Regression: a read timeout used to escape as TimeoutError and crash the whole report.
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "llm_last_error.txt"
            with patch("weekly_close.llm.client.LLM_ERROR_LOG", log_path), \
                    patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"):
                with patch(
                    "weekly_close.llm.client.urllib.request.urlopen",
                    side_effect=TimeoutError("The read operation timed out"),
                ):
                    result = generate_ai_forecast(*FORECAST_ARGS)

        self.assertIn("Automated fallback forecast", json.loads(result)["Summary"])

    def test_call_gemini_wraps_connection_errors(self) -> None:
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"):
            with patch(
                "weekly_close.llm.client.urllib.request.urlopen",
                side_effect=ConnectionResetError("connection reset by peer"),
            ):
                with self.assertRaises(LLMUnavailableError):
                    _call_gemini("prompt", system_prompt="sys", max_tokens=10, temperature=0.0)

    def test_generate_ai_forecast_reraises_non_transient_errors(self) -> None:
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"):
            with patch(
                "weekly_close.llm.client._call_gemini",
                side_effect=LLMUnavailableError("HTTP 400: API key not valid"),
            ):
                with self.assertRaises(LLMUnavailableError):
                    generate_ai_forecast(*FORECAST_ARGS)


class ProviderSettingTests(unittest.TestCase):
    def setUp(self) -> None:
        sleep = patch("weekly_close.llm.client.time.sleep")
        self.sleep_mock = sleep.start()
        self.addCleanup(sleep.stop)

    def test_busy_gemini_is_retried_once(self) -> None:
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"),                 patch.dict(os.environ, {"LLM_PROVIDER": "gemini"}):
            with patch(
                "weekly_close.llm.client._call_gemini",
                side_effect=[LLMUnavailableError("HTTP 503 UNAVAILABLE"), '{"Summary": "ok"}'],
            ) as mock_call:
                result = generate_ai_forecast(*FORECAST_ARGS)

        self.assertEqual(result, '{"Summary": "ok"}')
        self.assertEqual(mock_call.call_count, 2)
        self.sleep_mock.assert_called_once()

    def test_other_errors_are_not_retried(self) -> None:
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"),                 patch.dict(os.environ, {"LLM_PROVIDER": ""}):
            with patch(
                "weekly_close.llm.client._call_gemini",
                side_effect=LLMUnavailableError("HTTP 400: API key not valid"),
            ) as mock_call:
                with self.assertRaises(LLMUnavailableError):
                    answer_question("Why?", "context")
        self.assertEqual(mock_call.call_count, 1)
        self.sleep_mock.assert_not_called()

    def test_provider_none_never_calls_gemini(self) -> None:
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"),                 patch.dict(os.environ, {"LLM_PROVIDER": "none", "LLM_MOCK": ""}):
            with patch("weekly_close.llm.client._call_gemini") as mock_call:
                self.assertFalse(is_llm_enabled())
                result = generate_ai_forecast(*FORECAST_ARGS)
                with self.assertRaises(LLMUnavailableError):
                    answer_question("Why?", "context")

        mock_call.assert_not_called()
        self.assertIn("LLM_PROVIDER=none", json.loads(result)["Outlook"])

    def test_unknown_provider_warns_and_uses_fallback(self) -> None:
        import io
        from contextlib import redirect_stderr

        stderr = io.StringIO()
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"),                 patch.dict(os.environ, {"LLM_PROVIDER": "gemnii"}), redirect_stderr(stderr):
            self.assertIsNone(get_provider())
        self.assertIn("unknown LLM_PROVIDER 'gemnii'", stderr.getvalue())

    def test_provider_name_is_case_insensitive(self) -> None:
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "test-key"),                 patch.dict(os.environ, {"LLM_PROVIDER": " Gemini "}):
            self.assertEqual(get_provider().name, "gemini")

    def test_api_key_is_sent_in_a_header_not_the_url(self) -> None:
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "hi"}]}}]}
        ).encode("utf-8")
        with patch("weekly_close.llm.client.GOOGLE_API_KEY", "secret-key"):
            with patch("weekly_close.llm.client.urllib.request.urlopen", return_value=response) as urlopen:
                self.assertEqual(_call_gemini("p", system_prompt="s", max_tokens=5, temperature=0.0), "hi")

        request = urlopen.call_args[0][0]
        self.assertNotIn("secret-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "secret-key")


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


class ForecastPromptUnitTests(unittest.TestCase):
    def build(self, **overrides):
        from weekly_close.llm.client import _build_forecast_prompt

        args = {
            "ticker": "SWEC-B.ST",
            "metrics": {
                "pe_ratio": 22.042685,
                "dividend_yield": 0.0257,
                "market_cap": 52_235_415_552,
                "eps": 6.56,
                "beta": None,
                "currency": "SEK",
            },
            "performance": {"today": 0.0035, "one_week": -0.0712, "six_months": 0.108},
            "news": [],
            "ownership": {"institutional_percent": 0.73753, "insider_percent": None, "major_holders": "N/A"},
        }
        args.update(overrides)
        return _build_forecast_prompt(**args)

    def test_fractions_are_stated_as_percentages(self) -> None:
        prompt = self.build()
        self.assertIn("- Last trading day: +0.35%", prompt)
        self.assertIn("- 1 week: -7.12%", prompt)
        self.assertIn("- Dividend yield: 2.57%", prompt)
        self.assertIn("- Held by institutions: 73.75%", prompt)
        self.assertNotIn("0.0035", prompt)
        self.assertNotIn("0.73753", prompt)

    def test_amounts_carry_their_currency(self) -> None:
        prompt = self.build()
        self.assertIn("- Market capitalisation: 52.2 billion SEK", prompt)
        self.assertIn("- Earnings per share (trailing 12 months): 6.56 SEK", prompt)
        self.assertIn("- P/E ratio (trailing): 22.04", prompt)
        self.assertIn("- Trading currency: SEK", prompt)

    def test_missing_values_say_unavailable(self) -> None:
        prompt = self.build()
        self.assertIn("- Beta: unavailable", prompt)
        self.assertIn("- Held by insiders: unavailable", prompt)
        self.assertNotIn("Major holders", prompt)
        self.assertNotIn("None", prompt)

    def test_unknown_metrics_are_kept(self) -> None:
        prompt = self.build(metrics={"free_cash_flow_note": "positive"})
        self.assertIn("- free_cash_flow_note: positive", prompt)
