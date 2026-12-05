import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from weekly_close.report.builder import news_items
from weekly_close.seen_news import (
    DEFAULT_STATE_PATH,
    SeenNews,
    item_key,
    load_seen,
    save_seen,
    state_path,
)

TODAY = date(2026, 12, 4)
OLD = {"title": "Old news", "publisher": "Cision", "link": "https://news.cision.com/se/a/r/old,c1?utm_source=rss"}
FRESH = {"title": "Fresh news", "publisher": "Cision", "link": "https://news.cision.com/se/a/r/fresh,c2"}


class ItemKeyTests(unittest.TestCase):
    def test_link_ignores_tracking_parameters_and_case(self):
        self.assertEqual(
            item_key({"link": "HTTPS://News.Cision.com/se/a/r/old,c1/?utm_source=rss#top"}),
            "https://news.cision.com/se/a/r/old,c1",
        )

    def test_title_is_used_without_a_link(self):
        self.assertEqual(item_key({"title": "  Interim   Report "}), "title:interim report")
        self.assertIsNone(item_key({"title": "", "link": ""}))


class SeenNewsTests(unittest.TestCase):
    def test_first_run_marks_nothing_new(self):
        state = SeenNews(first_run=True)
        self.assertFalse(state.is_new("ABC", FRESH))

    def test_split_after_remembering(self):
        state = SeenNews()
        state.remember("abc", [OLD], TODAY)
        new, earlier = state.split("ABC", [OLD, FRESH])
        self.assertEqual(new, [FRESH])
        self.assertEqual(earlier, [OLD])

    def test_remember_keeps_the_first_date(self):
        state = SeenNews()
        state.remember("ABC", [OLD], date(2026, 11, 1))
        state.remember("ABC", [OLD], TODAY)
        self.assertEqual(list(state.tickers["ABC"].values()), ["2026-11-01"])

    def test_prune_drops_old_entries_and_empty_tickers(self):
        state = SeenNews()
        state.remember("ABC", [OLD], date(2024, 1, 1))
        state.remember("XYZ", [OLD], date(2024, 1, 1))
        state.remember("XYZ", [FRESH], TODAY)
        state.prune(TODAY)
        self.assertNotIn("ABC", state.tickers)
        self.assertEqual(list(state.tickers["XYZ"]), [item_key(FRESH)])


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state" / "seen.json"

    def test_round_trip(self):
        state = SeenNews()
        state.remember("ABC", [OLD, FRESH], TODAY)
        save_seen(state, self.path)
        loaded = load_seen(self.path)
        self.assertFalse(loaded.first_run)
        self.assertEqual(loaded.tickers, state.tickers)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["version"], 1)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_missing_or_damaged_file_starts_fresh(self):
        self.assertTrue(load_seen(self.path).first_run)
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json", encoding="utf-8")
        self.assertTrue(load_seen(self.path).first_run)

    def test_state_path_setting(self):
        self.assertEqual(state_path({}), DEFAULT_STATE_PATH)
        self.assertEqual(state_path({"WEEKLY_CLOSE_STATE_PATH": "cache/seen.json"}), Path("cache/seen.json"))


class NewsLinesTests(unittest.TestCase):
    def test_new_items_come_first_and_are_marked(self):
        state = SeenNews()
        state.remember("ABC", [OLD], TODAY)
        items = news_items("ABC", [OLD, FRESH], state)
        self.assertEqual([(item.title, item.is_new) for item in items], [("Fresh news", True), ("Old news", False)])
        # Now both are remembered.
        self.assertEqual(state.split("ABC", [OLD, FRESH]), ([], [OLD, FRESH]))

    def test_without_state_nothing_is_marked(self):
        [item] = news_items("ABC", [FRESH])
        self.assertEqual((item.title, item.link, item.publisher, item.is_new), ("Fresh news", FRESH["link"], "Cision", False))


if __name__ == "__main__":
    unittest.main()
