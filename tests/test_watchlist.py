import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from weekly_close.storage import add_ticker, initialize_database
from weekly_close.watchlist import (
    Entry,
    add_to_watchlist,
    format_watchlist,
    load_watchlist,
    parse_watchlist,
    remove_from_watchlist,
    search_stocks,
)


class WatchlistFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "watchlist.txt"

    def test_parse_ignores_comments_and_blank_lines(self) -> None:
        text = "# header\n\nbrav.st   Bravida Holding AB\nSWEC-B.ST\n  # indented comment\n"
        self.assertEqual(
            parse_watchlist(text),
            [Entry("BRAV.ST", "Bravida Holding AB"), Entry("SWEC-B.ST", None)],
        )

    def test_format_round_trips_sorted(self) -> None:
        entries = [Entry("SWEC-B.ST", "Sweco AB"), Entry("BRAV.ST", None)]
        text = format_watchlist(entries)
        self.assertTrue(text.startswith("# The Weekly Close watchlist"))
        self.assertEqual(parse_watchlist(text), [Entry("BRAV.ST", None), Entry("SWEC-B.ST", "Sweco AB")])

    def test_thesis_after_a_bar_round_trips(self) -> None:
        text = (
            "BRAV.ST  Bravida Holding AB | thesis: margin recovery; watch: operating_margin > 6%\n"
            "SWEC-B.ST | watch: pe < 20\n"
            "INVE-B.ST Investor | no keys here\n"
        )
        entries = parse_watchlist(text)
        self.assertEqual(entries, [
            Entry("BRAV.ST", "Bravida Holding AB", "margin recovery", "operating_margin > 6%"),
            Entry("SWEC-B.ST", None, None, "pe < 20"),
            Entry("INVE-B.ST", "Investor"),
        ])
        self.assertEqual(parse_watchlist(format_watchlist(entries)), sorted(entries, key=lambda e: e.ticker))
        self.assertIn("SWEC-B.ST | watch: pe < 20\n", format_watchlist(entries))

    def test_renaming_keeps_the_thesis(self) -> None:
        self.path.write_text("BRAV.ST Bravida | thesis: margin recovery; watch: margin > 6%\n", encoding="utf-8")
        add_to_watchlist("BRAV.ST", "Bravida Holding AB", path=self.path)
        self.assertEqual(load_watchlist(self.path),
                         [Entry("BRAV.ST", "Bravida Holding AB", "margin recovery", "margin > 6%")])

    def test_add_rename_and_remove(self) -> None:
        add_to_watchlist("swec-b.st", path=self.path)
        add_to_watchlist("SWEC-B.ST", "Sweco AB", path=self.path)  # same stock: renamed, not duplicated
        add_to_watchlist("BRAV.ST", path=self.path)
        self.assertEqual(load_watchlist(self.path), [Entry("BRAV.ST"), Entry("SWEC-B.ST", "Sweco AB")])

        self.assertTrue(remove_from_watchlist("swec-b.st", path=self.path))
        self.assertFalse(remove_from_watchlist("NOPE.ST", path=self.path))
        self.assertEqual(load_watchlist(self.path), [Entry("BRAV.ST")])
        self.assertIsNone(add_to_watchlist("  ", path=self.path))

    def test_file_uses_unix_line_endings(self) -> None:
        add_to_watchlist("BRAV.ST", path=self.path)
        self.assertNotIn(b"\r\n", self.path.read_bytes())

    def test_database_watchlist_is_moved_to_the_file_once(self) -> None:
        connection = initialize_database(Path(self.tmp.name) / "old.db")
        self.addCleanup(connection.close)
        add_ticker(connection, "INVE-B.ST", "Investor")

        with redirect_stdout(io.StringIO()) as out:
            entries = load_watchlist(self.path, connection=connection)
        self.assertEqual(entries, [Entry("INVE-B.ST", "Investor")])
        self.assertTrue(self.path.exists())
        self.assertIn("Moved the watchlist", out.getvalue())

        # From now on the file wins, even if the database changes.
        add_ticker(connection, "BRAV.ST")
        self.assertEqual(load_watchlist(self.path, connection=connection), [Entry("INVE-B.ST", "Investor")])

    def test_missing_file_and_no_database_is_empty(self) -> None:
        self.assertEqual(load_watchlist(self.path), [])
        self.assertFalse(self.path.exists())


class SearchStocksTests(unittest.TestCase):
    QUOTES = [
        {"symbol": "VLVLY", "shortname": "Volvo AB", "exchange": "PNK", "quoteType": "EQUITY"},
        {"symbol": "VOLCAR-B.ST", "longname": "Volvo Car AB (publ.)", "exchange": "STO", "quoteType": "EQUITY"},
        {"symbol": "VOLV-B.ST", "longname": "AB  Volvo (publ)", "exchange": "STO", "quoteType": "EQUITY"},
        {"symbol": "VOLVO-FUND", "shortname": "A fund", "exchange": "NAS", "quoteType": "MUTUALFUND"},
    ]

    @patch("yfinance.Search")
    def test_nordic_listings_first_and_only_equities(self, search_mock) -> None:
        search_mock.return_value.quotes = self.QUOTES
        results = search_stocks("Volvo")
        self.assertEqual([r.ticker for r in results], ["VOLCAR-B.ST", "VOLV-B.ST", "VLVLY"])
        self.assertEqual(results[1].name, "AB Volvo (publ)")

    @patch("yfinance.Search", side_effect=RuntimeError("offline"))
    def test_search_failure_returns_nothing(self, _search) -> None:
        self.assertEqual(search_stocks("Volvo"), [])

    def test_empty_query_makes_no_request(self) -> None:
        with patch("yfinance.Search") as search_mock:
            self.assertEqual(search_stocks("  "), [])
            search_mock.assert_not_called()


class InteractiveAddTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "watchlist.txt"
        # The CLI uses the default path; point it at the temporary file.
        patcher = patch("weekly_close.watchlist.WATCHLIST_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    @patch("weekly_close.cli.search_stocks")
    def test_pick_a_match_by_number(self, search_mock) -> None:
        from weekly_close.cli import interactive_add_ticker
        from weekly_close.watchlist import SearchResult

        search_mock.return_value = [
            SearchResult("VOLCAR-B.ST", "Volvo Car AB (publ.)", "STO"),
            SearchResult("VOLV-B.ST", "AB Volvo (publ)", "STO"),
        ]
        with patch("builtins.input", side_effect=["Volvo", "2"]), redirect_stdout(io.StringIO()):
            interactive_add_ticker(connection=None)
        self.assertEqual(load_watchlist(self.path), [Entry("VOLV-B.ST", "AB Volvo (publ)")])

    @patch("weekly_close.cli.search_stocks", return_value=[])
    def test_unknown_ticker_is_added_as_typed(self, _search) -> None:
        from weekly_close.cli import interactive_add_ticker

        with patch("builtins.input", side_effect=["abc.st"]), redirect_stdout(io.StringIO()):
            interactive_add_ticker(connection=None)
        self.assertEqual(load_watchlist(self.path), [Entry("ABC.ST")])


if __name__ == "__main__":
    unittest.main()
