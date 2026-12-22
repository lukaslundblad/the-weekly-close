import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from weekly_close.report.builder import mark_new_releases, news_items
from weekly_close.report.model import PressRelease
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


class PressReleaseTests(unittest.TestCase):
    def setUp(self):
        self.old = PressRelease("2026-11-28", OLD["title"], OLD["link"])
        self.fresh = PressRelease("2026-12-03", FRESH["title"], FRESH["link"])

    def test_only_unseen_releases_are_marked(self):
        state = SeenNews()
        state.remember_releases("ABC", [OLD], TODAY)
        mark_new_releases("abc", [self.fresh, self.old], None, state)
        self.assertEqual((self.fresh.is_new, self.old.is_new), (True, False))
        # Now both are remembered.
        mark_new_releases("ABC", [self.fresh, self.old], None, state)
        self.assertEqual((self.fresh.is_new, self.old.is_new), (False, False))

    def test_an_old_release_shown_as_a_fallback_is_not_new(self):
        state = SeenNews()
        mark_new_releases("ABC", [self.old], "Nothing in the last 30 days.", state)
        self.assertFalse(self.old.is_new)
        self.assertFalse(state.is_new_release("ABC", OLD))

    def test_the_same_release_from_another_source_is_not_new(self):
        state = SeenNews()
        mark_new_releases("ABC", [self.fresh], None, state)
        elsewhere = PressRelease(self.fresh.day, "Fresh  News", "https://finance.yahoo.com/fresh.html")
        next_time = PressRelease("2026-12-10", self.fresh.title, "https://finance.yahoo.com/fresh-2.html")
        mark_new_releases("ABC", [elsewhere, next_time], None, state)
        self.assertEqual((elsewhere.is_new, next_time.is_new), (False, True))

    def test_same_link_in_the_news_feed_does_not_hide_a_new_release(self):
        state = SeenNews()
        state.remember("ABC", [FRESH], TODAY)
        self.assertTrue(state.is_new_release("ABC", FRESH))

    def test_state_from_before_releases_were_remembered_marks_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            before = SeenNews()
            before.remember("ABC", [OLD], TODAY)
            save_seen(before, path)
            state = load_seen(path)
            self.assertTrue(state.is_new("ABC", FRESH))
            # The flag covers the whole run, not just the first stock.
            for ticker in ("ABC", "XYZ"):
                mark_new_releases(ticker, [self.fresh], None, state)
                self.assertFalse(self.fresh.is_new)
            save_seen(state, path)
            self.assertTrue(load_seen(path).is_new_release("ABC", {"link": "https://news.cision.com/se/a/r/next,c3"}))

    def test_without_state_nothing_is_marked(self):
        mark_new_releases("ABC", [self.fresh], None)
        self.assertFalse(self.fresh.is_new)


if __name__ == "__main__":
    unittest.main()
