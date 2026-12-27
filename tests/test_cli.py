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


class CommandTests(unittest.TestCase):
    """Non-interactive commands, as used by scripts and the scheduled run."""

    def setUp(self) -> None:
        from weekly_close.storage import initialize_database

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.connection = initialize_database(Path(self.tmp.name) / "test.db")
        self.addCleanup(self.connection.close)
        # Commands may write files relative to the working directory (reports,
        # the watchlist file): keep them in the temporary folder.
        old_cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, old_cwd)

    def run_args(self, *argv: str) -> tuple[int, str, str]:
        import io
        from contextlib import redirect_stderr, redirect_stdout
        from weekly_close.cli import build_parser, run_command

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run_command(build_parser().parse_args(list(argv)), self.connection)
        return code, out.getvalue(), err.getvalue()

    def test_add_list_remove(self) -> None:
        self.assertEqual(self.run_args("add", "volv-b.st", "--name", "Volvo")[0], 0)
        self.run_args("add", "SWEC-B.ST")
        self.assertEqual(self.run_args("list")[1], "SWEC-B.ST\nVOLV-B.ST\tVolvo\n")
        self.run_args("remove", "volv-b.st")
        self.assertEqual(self.run_args("list")[1], "SWEC-B.ST\n")

    def test_report_on_empty_watchlist_fails(self) -> None:
        code, out, err = self.run_args("report")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Watchlist is empty", err)

    def test_report_uses_watchlist_and_prints_only_the_path(self) -> None:
        from unittest.mock import patch

        self.run_args("add", "SWEC-B.ST")
        with patch("weekly_close.cli.generate_weekly_report", return_value="/tmp/report.md") as generate:
            code, out, _ = self.run_args("report", "--no-outlook")
        self.assertEqual(code, 0)
        self.assertEqual(out, "/tmp/report.md\n")
        generate.assert_called_once_with(self.connection, ["SWEC-B.ST"], include_outlook=False)

    def test_check_ai_says_whether_the_key_works(self) -> None:
        from unittest.mock import patch

        with patch("weekly_close.cli.check_llm", return_value=(True, "The key works.")):
            self.assertEqual(self.run_args("check-ai")[:2], (0, "The key works.\n"))
        with patch("weekly_close.cli.check_llm", return_value=(False, "No key.")):
            self.assertEqual(self.run_args("check-ai")[:2], (1, "No key.\n"))

    def test_old_no_forecast_flag_still_works(self) -> None:
        from unittest.mock import patch

        with patch("weekly_close.cli.generate_weekly_report", return_value="r.md") as generate:
            self.run_args("report", "--no-forecast", "--tickers", "SWEC-B.ST")
        generate.assert_called_once_with(self.connection, ["SWEC-B.ST"], include_outlook=False)

    def test_beginner_flag(self) -> None:
        from unittest.mock import patch

        with patch("weekly_close.cli.generate_weekly_report", return_value="r.md") as generate:
            self.run_args("report", "--beginner", "--tickers", "SWEC-B.ST")
        generate.assert_called_once_with(
            self.connection, ["SWEC-B.ST"], include_outlook=True, audience="beginner"
        )

    def test_report_open_flag_opens_the_web_edition(self) -> None:
        from unittest.mock import patch

        with patch("weekly_close.cli.generate_weekly_report", return_value="out/r.md"), \
                patch("weekly_close.cli.open_edition", return_value=Path("site/2026-49/index.html")) as opened:
            code, out, _ = self.run_args("report", "--open", "--beginner", "--tickers", "SWEC-B.ST")
        self.assertEqual(code, 0)
        self.assertEqual(out, "out/r.md\n")
        opened.assert_called_once_with(Path("out/r.json"), audience="beginner")

    def test_open_without_reports_says_so(self) -> None:
        from unittest.mock import patch

        with patch("weekly_close.cli.find_latest_report", return_value=None):
            code, _, err = self.run_args("open")
        self.assertEqual(code, 1)
        self.assertIn("No report yet", err)

    def test_report_with_explicit_tickers(self) -> None:
        from unittest.mock import patch

        with patch("weekly_close.cli.generate_weekly_report", return_value="r.md") as generate:
            self.run_args("report", "--tickers", "volv-b.st", "ERIC-B.ST")
        generate.assert_called_once_with(self.connection, ["VOLV-B.ST", "ERIC-B.ST"], include_outlook=True)
