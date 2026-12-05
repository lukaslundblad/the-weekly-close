import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

from weekly_close.llm.client import (
    OUTLOOK_KEYS,
    OUTLOOK_SCHEMA,
    LLMUnavailableError,
    _call_gemini,
    answer_question,
    generate_ai_outlook,
    get_provider,
    is_llm_enabled,
    parse_outlook,
)

VALID_ANSWER = json.dumps({key: f"{key} text." for key in OUTLOOK_KEYS})

OUTLOOK_ARGS = (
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

    def test_generate_ai_outlook_uses_gemini_backend(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}):
            with patch("weekly_close.llm.client._call_gemini", return_value=VALID_ANSWER) as mock_call:
                result = generate_ai_outlook(*OUTLOOK_ARGS)

        self.assertEqual(result["Summary"], "Summary text.")
        mock_call.assert_called_once()
        # The schema and a real system instruction are sent with the request.
        self.assertEqual(mock_call.call_args.kwargs["response_schema"], OUTLOOK_SCHEMA)
        self.assertIn("never buy, sell or hold", mock_call.call_args.kwargs["system_prompt"])

    def test_answer_that_does_not_match_the_schema_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "llm_last_error.txt"
            cache_path = Path(tmp) / "llm_cache.json"
            with patch("weekly_close.llm.client.LLM_ERROR_LOG", log_path), \
                    patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}), \
                    patch("weekly_close.llm.client._call_gemini", return_value='{"Summary": "cut off'):
                result = generate_ai_outlook(*OUTLOOK_ARGS, cache_path=cache_path)

            self.assertIn("could not be read", result["Outlook"])
            self.assertTrue(log_path.exists())
            self.assertFalse(cache_path.exists())

    def test_generate_ai_outlook_without_key_returns_fallback_json(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "", "GEMINI_API_KEY": ""}), patch.dict(os.environ, {"LLM_MOCK": ""}):
            with patch("weekly_close.llm.client._call_gemini") as mock_call:
                result = generate_ai_outlook(
                    "VOLV-B.ST",
                    {"market_cap": 5e11},
                    {"today": 0.01, "one_week": 0.03, "six_months": 0.10},
                    [],
                    {},
                )

        mock_call.assert_not_called()
        data = result
        self.assertEqual(set(data), {"Summary", "Strengths", "Risks", "Outlook"})
        self.assertIn("positive", data["Summary"])
        self.assertIn("Large market cap", data["Strengths"])

    def test_generate_ai_outlook_falls_back_on_503(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "output" / "llm_last_error.txt"
            with patch("weekly_close.llm.client.LLM_ERROR_LOG", log_path), \
                    patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}):
                with patch(
                    "weekly_close.llm.client._call_gemini",
                    side_effect=LLMUnavailableError("HTTP 503: model overloaded, high demand"),
                ) as mock_call:
                    result = generate_ai_outlook(*OUTLOOK_ARGS)

            self.assertIn("Automated fallback outlook", result["Summary"])
            self.assertTrue(log_path.exists())
            # Tried once, retried once, then fell back.
            self.assertEqual(mock_call.call_count, 2)

    def test_generate_ai_outlook_falls_back_when_gemini_times_out(self) -> None:
        # Regression: a read timeout used to escape as TimeoutError and crash the whole report.
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "llm_last_error.txt"
            with patch("weekly_close.llm.client.LLM_ERROR_LOG", log_path), \
                    patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}):
                with patch(
                    "weekly_close.llm.client.urllib.request.urlopen",
                    side_effect=TimeoutError("The read operation timed out"),
                ):
                    result = generate_ai_outlook(*OUTLOOK_ARGS)

        self.assertIn("Automated fallback outlook", result["Summary"])

    def test_call_gemini_wraps_connection_errors(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}):
            with patch(
                "weekly_close.llm.client.urllib.request.urlopen",
                side_effect=ConnectionResetError("connection reset by peer"),
            ):
                with self.assertRaises(LLMUnavailableError):
                    _call_gemini("prompt", system_prompt="sys", max_tokens=10, temperature=0.0)

    def test_generate_ai_outlook_reraises_non_transient_errors(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}):
            with patch(
                "weekly_close.llm.client._call_gemini",
                side_effect=LLMUnavailableError("HTTP 400: API key not valid"),
            ):
                with self.assertRaises(LLMUnavailableError):
                    generate_ai_outlook(*OUTLOOK_ARGS)


class ProviderSettingTests(unittest.TestCase):
    def setUp(self) -> None:
        sleep = patch("weekly_close.llm.client.time.sleep")
        self.sleep_mock = sleep.start()
        self.addCleanup(sleep.stop)

    def test_busy_gemini_is_retried_once(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}),                 patch.dict(os.environ, {"LLM_PROVIDER": "gemini"}):
            with patch(
                "weekly_close.llm.client._call_gemini",
                side_effect=[LLMUnavailableError("HTTP 503 UNAVAILABLE"), VALID_ANSWER],
            ) as mock_call:
                result = generate_ai_outlook(*OUTLOOK_ARGS)

        self.assertEqual(result["Risks"], "Risks text.")
        self.assertEqual(mock_call.call_count, 2)
        self.sleep_mock.assert_called_once()

    def test_other_errors_are_not_retried(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}),                 patch.dict(os.environ, {"LLM_PROVIDER": ""}):
            with patch(
                "weekly_close.llm.client._call_gemini",
                side_effect=LLMUnavailableError("HTTP 400: API key not valid"),
            ) as mock_call:
                with self.assertRaises(LLMUnavailableError):
                    answer_question("Why?", "context")
        self.assertEqual(mock_call.call_count, 1)
        self.sleep_mock.assert_not_called()

    def test_provider_none_never_calls_gemini(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}),                 patch.dict(os.environ, {"LLM_PROVIDER": "none", "LLM_MOCK": ""}):
            with patch("weekly_close.llm.client._call_gemini") as mock_call:
                self.assertFalse(is_llm_enabled())
                result = generate_ai_outlook(*OUTLOOK_ARGS)
                with self.assertRaises(LLMUnavailableError):
                    answer_question("Why?", "context")

        mock_call.assert_not_called()
        self.assertIn("LLM_PROVIDER=none", result["Outlook"])

    def test_unknown_provider_warns_and_uses_fallback(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": "", "LLM_PROVIDER": "gemnii"}), \
                self.assertLogs("weekly_close.llm.client", level="WARNING") as logs:
            self.assertIsNone(get_provider())
        self.assertIn("unknown LLM_PROVIDER 'gemnii'", logs.output[0])

    def test_provider_name_is_case_insensitive(self) -> None:
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": ""}),                 patch.dict(os.environ, {"LLM_PROVIDER": " Gemini "}):
            self.assertEqual(get_provider().name, "gemini")

    def test_api_key_is_sent_in_a_header_not_the_url(self) -> None:
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "hi"}]}}]}
        ).encode("utf-8")
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "secret-key", "GEMINI_API_KEY": ""}):
            with patch("weekly_close.llm.client.urllib.request.urlopen", return_value=response) as urlopen:
                self.assertEqual(_call_gemini("p", system_prompt="s", max_tokens=5, temperature=0.0), "hi")

        request = urlopen.call_args[0][0]
        self.assertNotIn("secret-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "secret-key")


class GeminiRequestTests(unittest.TestCase):
    def test_schema_request_asks_for_json_with_a_system_instruction(self) -> None:
        from weekly_close.llm.client import GEMINI_URL, _gemini_payload

        payload = _gemini_payload(
            "task", system_prompt="be careful", max_tokens=10, temperature=0.1, response_schema=OUTLOOK_SCHEMA
        )
        self.assertEqual(payload["systemInstruction"], {"parts": [{"text": "be careful"}]})
        self.assertEqual(payload["contents"][0]["parts"][0]["text"], "task")
        self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(payload["generationConfig"]["responseJsonSchema"], OUTLOOK_SCHEMA)
        self.assertIn("/v1beta/", GEMINI_URL)

    def test_plain_request_has_no_schema(self) -> None:
        from weekly_close.llm.client import _gemini_payload

        payload = _gemini_payload("q", system_prompt="s", max_tokens=10, temperature=0.1)
        self.assertNotIn("responseJsonSchema", payload["generationConfig"])


class ParseOutlookTests(unittest.TestCase):
    def test_parses_the_four_fields(self) -> None:
        self.assertEqual(parse_outlook(VALID_ANSWER)["Outlook"], "Outlook text.")

    def test_missing_field_is_rejected(self) -> None:
        self.assertIsNone(parse_outlook('{"Summary": "ok"}'))

    def test_non_string_field_is_rejected(self) -> None:
        answer = json.dumps({key: ["a", "b"] for key in OUTLOOK_KEYS})
        self.assertIsNone(parse_outlook(answer))

    def test_prose_is_rejected(self) -> None:
        self.assertIsNone(parse_outlook("Summary: things look fine."))


if __name__ == "__main__":
    unittest.main()


class OutlookPromptUnitTests(unittest.TestCase):
    def build(self, **overrides):
        from weekly_close.llm.client import _build_outlook_prompt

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
        return _build_outlook_prompt(**args)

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
