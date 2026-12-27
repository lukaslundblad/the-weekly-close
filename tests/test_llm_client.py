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
        turn = patch("weekly_close.llm.client._wait_for_turn")
        turn.start()
        self.addCleanup(turn.stop)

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
                    _call_gemini("prompt", system_prompt="sys", max_tokens=10)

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
        turn = patch("weekly_close.llm.client._wait_for_turn")
        turn.start()
        self.addCleanup(turn.stop)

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

    def _ask_with_errors(self, *results):
        env = {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": "", "LLM_PROVIDER": ""}
        with patch.dict(os.environ, env), \
                patch("weekly_close.llm.client._call_gemini", side_effect=results) as mock_call:
            try:
                answer = answer_question("Why?", "context")
            except LLMUnavailableError:
                answer = None
        return answer, mock_call.call_count

    def test_too_many_requests_waits_as_long_as_google_asks(self) -> None:
        busy = LLMUnavailableError('HTTP 429: {"status": "RESOURCE_EXHAUSTED", "retryDelay": "12s"}')
        self.assertEqual(self._ask_with_errors(busy, "answer"), ("answer", 2))
        self.sleep_mock.assert_called_once_with(13.0)

    def test_a_long_or_unnamed_wait_is_capped(self) -> None:
        for detail in ('"retryDelay": "3000s"', "no delay given"):
            self.sleep_mock.reset_mock()
            self._ask_with_errors(LLMUnavailableError(f"HTTP 429: {detail}"), "answer")
            self.sleep_mock.assert_called_once_with(40)

    def test_a_used_up_day_is_not_retried(self) -> None:
        spent = LLMUnavailableError('HTTP 429: {"quotaId": "GenerateRequestsPerDayPerProject", "retryDelay": "9s"}')
        self.assertEqual(self._ask_with_errors(spent), (None, 1))
        self.sleep_mock.assert_not_called()

    def test_used_up_quota_gives_the_rule_based_outlook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, \
                patch("weekly_close.llm.client.LLM_ERROR_LOG", Path(tmp) / "error.txt"), \
                patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": "", "LLM_PROVIDER": ""}), \
                patch("weekly_close.llm.client._call_gemini", side_effect=LLMUnavailableError("HTTP 429: PerDay")), \
                self.assertLogs("weekly_close.llm.client", level="WARNING") as logs:
            result = generate_ai_outlook(*OUTLOOK_ARGS)
        self.assertIn("Automated fallback outlook", result["Summary"])
        self.assertIn("free Gemini limit is used up", logs.output[0])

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
                self.assertEqual(_call_gemini("p", system_prompt="s", max_tokens=5), "hi")

        request = urlopen.call_args[0][0]
        self.assertNotIn("secret-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "secret-key")


class PacingTests(unittest.TestCase):
    def test_requests_are_spaced_out(self) -> None:
        from weekly_close.llm import client

        with patch.object(client, "_next_turn", 0.0), \
                patch("weekly_close.llm.client.time.monotonic", return_value=100.0), \
                patch("weekly_close.llm.client.time.sleep") as sleep:
            for _ in range(3):
                client._wait_for_turn()
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [4.5, 9.0])
        self.assertLess(60 / client._SECONDS_BETWEEN_REQUESTS, 15)  # the free tier's limit per minute


class CheckTests(unittest.TestCase):
    """`weekly-close check-ai`: does the key work, and if not, why, in plain words."""

    def check(self, error: str | None = None, **env: str) -> tuple[bool, str]:
        from weekly_close.llm.client import check_llm

        settings = {"GOOGLE_API_KEY": "", "GEMINI_API_KEY": "secret-key", "LLM_PROVIDER": "", **env}
        with patch.dict(os.environ, settings), \
                patch("weekly_close.llm.client._wait_for_turn"), \
                patch("weekly_close.llm.client.time.sleep"), \
                patch("weekly_close.llm.client._call_gemini",
                      side_effect=LLMUnavailableError(error) if error else None, return_value="OK"):
            return check_llm()

    def test_a_working_key(self) -> None:
        works, message = self.check()
        self.assertTrue(works)
        self.assertIn("The Gemini key works", message)

    def test_reasons_it_does_not_work(self) -> None:
        for error, expected in (
            ('HTTP 400: {"message": "API key not valid.", "reason": "API_KEY_INVALID"}', "does not recognise"),
            ('HTTP 403: {"status": "PERMISSION_DENIED"}', "blocked or restricted"),
            ("HTTP 404: model not found", "no longer offers"),
            ("HTTP 429: RESOURCE_EXHAUSTED", "free Gemini limit is used up"),
            ("HTTP 503: overloaded", "busy"),
            ("HTTP 400: something\nelse", "Gemini could not be used: HTTP 400: something else"),
        ):
            with self.subTest(error=error):
                works, message = self.check(error)
                self.assertFalse(works)
                self.assertIn(expected, message)
                self.assertNotIn("\n", message)  # GitHub shows one line per warning

    def test_without_a_key_or_turned_off(self) -> None:
        self.assertIn("No Gemini key is set", self.check(GEMINI_API_KEY="")[1])
        self.assertIn("turned off", self.check(LLM_PROVIDER="none")[1])

    def test_http_errors_carry_their_status(self) -> None:
        import io
        import urllib.error

        error = urllib.error.HTTPError("https://example.com", 403, "Forbidden", None, io.BytesIO(b"denied"))
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "secret-key"}), \
                patch("weekly_close.llm.client.urllib.request.urlopen", side_effect=error), \
                self.assertRaisesRegex(LLMUnavailableError, "HTTP 403: denied"):
            _call_gemini("p", system_prompt="s", max_tokens=5)


class GeminiRequestTests(unittest.TestCase):
    def test_schema_request_asks_for_json_with_a_system_instruction(self) -> None:
        from weekly_close.llm.client import GEMINI_URL, _gemini_payload

        payload = _gemini_payload(
            "task", system_prompt="be careful", max_tokens=10, response_schema=OUTLOOK_SCHEMA
        )
        self.assertEqual(payload["systemInstruction"], {"parts": [{"text": "be careful"}]})
        self.assertEqual(payload["contents"][0]["parts"][0]["text"], "task")
        self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(payload["generationConfig"]["responseJsonSchema"], OUTLOOK_SCHEMA)
        self.assertIn("/v1beta/", GEMINI_URL)

    def test_plain_request_has_no_schema(self) -> None:
        from weekly_close.llm.client import _gemini_payload

        payload = _gemini_payload("q", system_prompt="s", max_tokens=10)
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

    def test_company_and_dates_let_the_model_tell_new_from_old(self) -> None:
        import datetime as dt

        prompt = self.build(
            company="Sweco AB",
            today=dt.date(2026, 12, 27),
            news=[
                {"title": "Sweco wins contract", "publisher": "Reuters", "published": "2026-12-22T07:00:00Z"},
                {"title": "Undated", "publisher": "DI"},
            ],
        )
        self.assertIn("outlook for Sweco AB (SWEC-B.ST).\nToday is 2026-12-27.", prompt)
        self.assertIn("- Sweco wins contract (Reuters, 2026-12-22)", prompt)
        self.assertIn("- Undated (DI)", prompt)

    def test_headlines_about_other_companies_are_not_applied(self) -> None:
        prompt = self.build(news=[{"title": "Berkshire Hathaway and succession", "publisher": "P"}])
        self.assertIn("never apply what they say about others to this company", prompt)

    def test_releases_fit_next_to_a_full_news_list(self) -> None:
        news = [{"title": f"Item {number}", "publisher": "P"} for number in range(8)]
        self.assertIn("- Item 7 (P)", self.build(news=news))

    def test_unknown_metrics_are_kept(self) -> None:
        prompt = self.build(metrics={"free_cash_flow_note": "positive"})
        self.assertIn("- free_cash_flow_note: positive", prompt)
