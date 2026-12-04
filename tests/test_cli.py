import os
import tempfile
import time
import unittest
from pathlib import Path

from weekly_close.cli import find_latest_report


class FindLatestReportTests(unittest.TestCase):
    def test_returns_none_when_no_reports_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(find_latest_report(Path(tmp)))

    def test_returns_most_recently_written_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            older = Path(tmp) / "daily_report_2026-01-01_00-00-00.md"
            newer = Path(tmp) / "daily_report_2026-01-02_00-00-00.md"
            older.write_text("old", encoding="utf-8")
            newer.write_text("new", encoding="utf-8")
            now = time.time()
            os.utime(older, (now - 60, now - 60))
            os.utime(newer, (now, now))
            (Path(tmp) / "notes.md").write_text("not a report", encoding="utf-8")

            self.assertEqual(find_latest_report(Path(tmp)), newer)

    def test_finds_new_and_legacy_report_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "daily_report_2026-01-01_00-00-00.md"
            current = Path(tmp) / "weekly_close_2026-01-02_00-00-00.md"
            legacy.write_text("old", encoding="utf-8")
            current.write_text("new", encoding="utf-8")
            now = time.time()
            os.utime(current, (now - 60, now - 60))
            os.utime(legacy, (now, now))
            # Newest by write time wins, whichever naming it uses.
            self.assertEqual(find_latest_report(Path(tmp)), legacy)
            os.utime(current, (now + 60, now + 60))
            self.assertEqual(find_latest_report(Path(tmp)), current)


if __name__ == "__main__":
    unittest.main()
