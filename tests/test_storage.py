import tempfile
import unittest
from pathlib import Path

from weekly_close.storage import (
    add_ticker,
    get_latest_report,
    get_report_files,
    get_reports,
    initialize_database,
    list_tickers,
    remove_ticker,
    save_report,
    save_report_file,
)


class StorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # A nested path: initialize_database creates missing folders.
        self.connection = initialize_database(Path(self.tmp.name) / "data" / "test.db")
        self.addCleanup(self.connection.close)

    def test_initialize_is_idempotent(self) -> None:
        add_ticker(self.connection, "BRAV.ST")
        again = initialize_database(Path(self.tmp.name) / "data" / "test.db")
        self.addCleanup(again.close)
        self.assertEqual(list_tickers(again), [("BRAV.ST", None)])

    def test_watchlist_add_normalizes_and_ignores_duplicates(self) -> None:
        add_ticker(self.connection, " swec-b.st ", "Sweco")
        add_ticker(self.connection, "SWEC-B.ST", "Other name")
        add_ticker(self.connection, "brav.st")
        add_ticker(self.connection, "   ")
        self.assertEqual(list_tickers(self.connection), [("BRAV.ST", None), ("SWEC-B.ST", "Sweco")])

    def test_remove_normalizes(self) -> None:
        add_ticker(self.connection, "BRAV.ST")
        remove_ticker(self.connection, "brav.st ")
        remove_ticker(self.connection, "NOT-THERE.ST")
        self.assertEqual(list_tickers(self.connection), [])

    def test_latest_report_wins_within_the_same_second(self) -> None:
        # generated_at has one-second resolution; a report run saves sections
        # in quick succession, so ties are normal.
        save_report(self.connection, "BRAV.ST", "first")
        save_report(self.connection, "BRAV.ST", "second")
        save_report(self.connection, "SWEC-B.ST", "other stock")
        self.assertEqual(get_latest_report(self.connection, "BRAV.ST"), "second")
        self.assertIsNone(get_latest_report(self.connection, "NOPE.ST"))

    def test_get_reports_newest_first_with_limit(self) -> None:
        for i in range(3):
            save_report(self.connection, "BRAV.ST", f"report {i}")
        reports = get_reports(self.connection, limit=2)
        self.assertEqual([content for _, _, _, content in reports], ["report 2", "report 1"])

    def test_report_files(self) -> None:
        save_report_file(self.connection, "/out/a.md", "A", description="first")
        save_report_file(self.connection, "/out/b.md", "B")
        save_report_file(self.connection, "/out/a.md", "A again")  # same path: kept once
        files = get_report_files(self.connection)
        self.assertEqual([(path, content) for _, path, _, _, content in files], [("/out/b.md", "B"), ("/out/a.md", "A")])


if __name__ == "__main__":
    unittest.main()
