import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from weekly_close.llm import cache
from weekly_close.llm.client import OUTLOOK_KEYS, generate_ai_outlook

VALID_ANSWER = json.dumps({key: key for key in OUTLOOK_KEYS})

OUTLOOK_ARGS = ("ABC.ST", {"pe_ratio": 10.0}, {"one_week": 0.01}, [], {})


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "llm_cache.json"

    def test_round_trip_and_expiry(self):
        cache.store("prompt", "answer", self.path, now=1000.0)
        self.assertEqual(cache.get_cached("prompt", self.path, now=1000.0 + 60), "answer")
        self.assertIsNone(cache.get_cached("other prompt", self.path, now=1000.0))
        self.assertIsNone(cache.get_cached("prompt", self.path, now=1000.0 + cache.MAX_AGE_SECONDS + 1))

    def test_store_drops_expired_entries(self):
        cache.store("old", "a", self.path, now=0.0)
        cache.store("new", "b", self.path, now=cache.MAX_AGE_SECONDS + 10.0)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(list(data), [cache.prompt_key("new")])

    def test_damaged_file_is_ignored(self):
        self.path.write_text("{broken", encoding="utf-8")
        self.assertIsNone(cache.get_cached("prompt", self.path))
        cache.store("prompt", "answer", self.path)
        self.assertEqual(cache.get_cached("prompt", self.path), "answer")

    def test_can_be_turned_off(self):
        with patch.dict(os.environ, {cache.DISABLE_VARIABLE: "1"}):
            cache.store("prompt", "answer", self.path)
            self.assertFalse(self.path.exists())


class OutlookCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "llm_cache.json"
        for patcher in (
            patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "GEMINI_API_KEY": "", "LLM_PROVIDER": ""}),
            patch("weekly_close.llm.client.LLM_ERROR_LOG", Path(self.tmp.name) / "err.txt"),
            patch("weekly_close.llm.client.time.sleep"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_second_identical_request_uses_the_cache(self):
        with patch("weekly_close.llm.client._call_gemini", return_value=VALID_ANSWER) as call:
            first = generate_ai_outlook(*OUTLOOK_ARGS, cache_path=self.path)
            second = generate_ai_outlook(*OUTLOOK_ARGS, cache_path=self.path)
        self.assertEqual(first, second)
        self.assertEqual(call.call_count, 1)

    def test_without_a_cache_path_nothing_is_stored(self):
        with patch("weekly_close.llm.client._call_gemini", return_value=VALID_ANSWER) as call:
            generate_ai_outlook(*OUTLOOK_ARGS)
            generate_ai_outlook(*OUTLOOK_ARGS)
        self.assertEqual(call.call_count, 2)
        self.assertFalse(self.path.exists())

    def test_fallback_answers_are_not_cached(self):
        from weekly_close.llm.client import LLMUnavailableError

        with patch("weekly_close.llm.client._call_gemini", side_effect=LLMUnavailableError("503 overloaded")):
            generate_ai_outlook(*OUTLOOK_ARGS, cache_path=self.path)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
