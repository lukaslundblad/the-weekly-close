import tempfile
import unittest
from datetime import date, UTC
from pathlib import Path
from unittest.mock import patch, MagicMock
import pandas as pd
from weekly_close.report.builder import (
    _short_summary,
    format_compact,
    format_currency,
    format_fraction,
    format_ratio,
    analyst_ratings,
    plot_recent_history,
    save_report_files,
    select_press_releases,
)
from weekly_close.fi_registers import Registers
from weekly_close.report.model import AnalystRatings, Outlook, PressRelease, StockSnapshot, WorldMarkets


def setUpModule():
    """What a test doesn't replace has no answer, instead of asking over the network.

    A machine with SEC_CONTACT set would otherwise read a week of filings from the SEC.
    """
    gone = RuntimeError("no network in tests")
    for name in ("Ticker", "download", "screen"):
        _start(patch(f"yfinance.{name}", side_effect=gone))
    _start(patch("weekly_close.us_cfo.start", return_value=None))


def _start(replacement):
    replacement.start()
    unittest.addModuleCleanup(replacement.stop)


class TestFormatting(unittest.TestCase):
    def test_format_currency_uses_the_stock_currency(self):
        self.assertEqual(format_currency(1234.5, "SEK"), "1,234.50 SEK")
        self.assertEqual(format_currency(1234.5), "1,234.50")
        self.assertEqual(format_currency(None, "SEK"), "N/A")

    def test_format_fraction(self):
        self.assertEqual(format_fraction(0.0162, signed=True), "+1.62%")
        self.assertEqual(format_fraction(-0.5562, signed=True), "-55.62%")
        self.assertEqual(format_fraction(0.73169), "73.17%")
        self.assertEqual(format_fraction(None), "N/A")

    def test_format_fraction_handles_gains_over_100_percent(self):
        # Guessing percent vs. fraction by size would show a 120% gain (1.2) as 1.20%.
        self.assertEqual(format_fraction(1.2, signed=True), "+120.00%")

    def test_format_compact(self):
        self.assertEqual(format_compact(31_783_925_760, "SEK"), "31.8B SEK")
        self.assertEqual(format_compact(1_279_560_646_656, "SEK"), "1.3T SEK")
        self.assertEqual(format_compact(620_405), "620.4K")
        self.assertEqual(format_compact(None), "N/A")

    def test_format_ratio(self):
        self.assertEqual(format_ratio(21.248304), "21.25")
        self.assertEqual(format_ratio(None), "N/A")

    def test_short_summary_keeps_first_sentence(self):
        text = "Bravida provides technical services. It was founded in 1922."
        self.assertEqual(_short_summary(text), "Bravida provides technical services.")
        self.assertEqual(_short_summary("Apple Inc. designs phones. It sells apps."), "Apple Inc. designs phones.")
        self.assertEqual(_short_summary("Word, " * 60), "Word, " * 38 + "Word...")
        self.assertIsNone(_short_summary(None))
        self.assertTrue(_short_summary("x" * 500).endswith("..."))


class TestEarningsLines(unittest.TestCase):
    def test_next_report_with_estimate_range(self):
        from weekly_close.report.builder import _earnings_lines

        item = {
            "Earnings Date": "2027-02-11",
            "Earnings Average": 2.34,
            "Earnings Low": 2.3,
            "Earnings High": 2.4,
            "Ex-Dividend Date": "2027-04-23",
        }
        self.assertEqual(
            _earnings_lines(item, today="2026-12-04"),
            ["Next report: 2027-02-11 (EPS estimate 2.34, range 2.30–2.40)", "Ex-dividend date: 2027-04-23"],
        )

    def test_past_ex_dividend_date_is_left_out(self):
        from weekly_close.report.builder import _earnings_lines

        item = {"Earnings Date": "2027-02-11", "Ex-Dividend Date": "2026-04-23"}
        self.assertEqual(_earnings_lines(item, today="2026-12-04"), ["Next report: 2027-02-11"])
        self.assertEqual(_earnings_lines({}, today="2026-12-04"), [])


class TestAnalystRatings(unittest.TestCase):
    def test_summarizes_latest_period_counts(self):
        records = [
            {"period": "0m", "strongBuy": 1, "buy": 3, "hold": 4, "sell": 0, "strongSell": 1},
            {"period": "-1m", "strongBuy": 0, "buy": 0, "hold": 9, "sell": 0, "strongSell": 0},
        ]
        self.assertEqual(analyst_ratings(records), AnalystRatings(buy=4, hold=4, sell=1))

    def test_returns_none_without_usable_data(self):
        self.assertIsNone(analyst_ratings([]))
        self.assertIsNone(analyst_ratings([{"period": "0m", "buy": 0, "hold": 0, "sell": 0}]))
        self.assertIsNone(analyst_ratings([{"Firm": "X", "To Grade": "Buy"}]))


class TestPressReleaseLines(unittest.TestCase):
    def setUp(self):
        from datetime import datetime

        self.now = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)

    def test_recent_releases_newest_first(self):
        releases = [
            {"title": "Old news", "link": "https://x/1", "pubDate": "2026-11-10T08:00:00+00:00", "type": "News"},
            {"title": "Q3 report", "link": "https://x/2", "pubDate": "2026-11-28T07:00:00+00:00", "type": "FinancialReport"},
        ]
        self.assertEqual(
            select_press_releases(releases, now=self.now),
            (
                [
                    PressRelease("2026-11-28", "Q3 report", "https://x/2", financial_report=True),
                    PressRelease("2026-11-10", "Old news", "https://x/1"),
                ],
                None,
            ),
        )

    def test_only_latest_when_nothing_is_recent(self):
        releases = [
            {"title": "A", "link": "https://x/a", "pubDate": "2026-08-01T08:00:00+00:00"},
            {"title": "B", "link": "https://x/b", "pubDate": "2026-09-01T08:00:00+00:00"},
        ]
        self.assertEqual(
            select_press_releases(releases, now=self.now),
            ([PressRelease("2026-09-01", "B", "https://x/b")], "Nothing in the last 30 days."),
        )

    def test_stale_or_undated_releases_are_left_out(self):
        releases = [
            {"title": "2008 news", "link": "https://x/old", "pubDate": "2008-08-18T08:00:00+00:00"},
            {"title": "No date", "link": "https://x/nodate", "pubDate": None},
        ]
        self.assertEqual(select_press_releases(releases, now=self.now), ([], None))
        self.assertEqual(select_press_releases([], now=self.now), ([], None))


class TestPressReleasesInSection(unittest.TestCase):
    @patch("weekly_close.report.builder.fetch_earnings_calendar", return_value=[])
    @patch("weekly_close.report.builder.fetch_analyst_recommendations", return_value=[])
    @patch("weekly_close.report.builder.fetch_insider_transactions", return_value=[])
    @patch("weekly_close.report.builder.fetch_basic_ownership_info", return_value={})
    @patch("weekly_close.report.builder.fetch_company_press_releases")
    @patch("weekly_close.report.builder.fetch_company_snapshot")
    @patch("weekly_close.report.builder.fetch_ticker_news", return_value=[])
    @patch("weekly_close.report.builder.plot_recent_history", return_value=None)
    @patch("weekly_close.report.builder.fetch_stock_metrics", return_value={})
    @patch("weekly_close.report.builder.fetch_stock_data")
    def test_searches_by_company_name(self, stock_data_mock, _metrics, _plot, _news, snapshot_mock, press_mock, *_):
        from datetime import datetime
        from weekly_close.report.builder import build_markdown_section

        stock_data_mock.return_value = pd.DataFrame(
            {"Close": [10.0, 11.0]}, index=pd.date_range("2026-01-01", periods=2, freq="D")
        )
        snapshot_mock.return_value = {"name": "Bravida Holding AB (publ)"}
        press_mock.return_value = [
            {
                "title": "Repurchase of shares",
                "link": "https://news.cision.com/bravida-holding-ab/r/x,c1",
                "pubDate": datetime.now(UTC).isoformat(),
                "type": "News",
            }
        ]
        section = build_markdown_section("BRAV.ST")

        press_mock.assert_called_once()
        self.assertEqual(press_mock.call_args[0][0], "Bravida Holding AB")
        self.assertEqual(press_mock.call_args[1]["ticker"], "BRAV.ST")
        self.assertFalse(press_mock.call_args[1]["fetch_content"])
        self.assertIn("### Press releases", section)
        self.assertIn("[Repurchase of shares](https://news.cision.com/bravida-holding-ab/r/x,c1)", section)

    @patch("weekly_close.report.builder.fetch_company_press_releases")
    @patch("weekly_close.report.builder.fetch_company_snapshot", return_value={"name": None})
    @patch("weekly_close.report.builder.fetch_ticker_news", return_value=[])
    @patch("weekly_close.report.builder.plot_recent_history", return_value=None)
    @patch("weekly_close.report.builder.fetch_stock_metrics", return_value={})
    @patch("weekly_close.report.builder.fetch_stock_data")
    def test_no_search_without_a_company_name(self, stock_data_mock, _metrics, _plot, _news, _snapshot, press_mock):
        from weekly_close.report.builder import build_markdown_section

        stock_data_mock.return_value = pd.DataFrame(
            {"Close": [10.0, 11.0]}, index=pd.date_range("2026-01-01", periods=2, freq="D")
        )
        with patch("weekly_close.report.builder.fetch_basic_ownership_info", return_value={}), \
             patch("weekly_close.report.builder.fetch_insider_transactions", return_value=[]), \
             patch("weekly_close.report.builder.fetch_analyst_recommendations", return_value=[]), \
             patch("weekly_close.report.builder.fetch_earnings_calendar", return_value=[]):
            section = build_markdown_section("NONAME.ST")
        press_mock.assert_not_called()
        self.assertNotIn("### Press releases", section)


class TestReportGenerator(unittest.TestCase):

    @patch("weekly_close.report.builder.fetch_stock_data")
    @patch("weekly_close.report.builder.fetch_stock_metrics")
    def test_build_markdown_section_without_history(self, metrics_mock, history_mock):
        history_mock.return_value = None
        metrics_mock.return_value = {}
        from weekly_close.report.builder import build_markdown_section

        section = build_markdown_section("TEST.ST")
        self.assertIn("Unable to fetch price history", section)

    def test_plot_recent_history_returns_relative_graph_path(self):
        history = pd.DataFrame(
            {"Close": [100.0, 105.0, 110.0, 115.0, 120.0, 125.0]},
            index=pd.date_range("2026-01-01", periods=6, freq="D"),
        )

        with patch("weekly_close.report.builder._draw_chart") as draw_mock:
            path = plot_recent_history(history, "BRAV.ST")
        self.assertEqual(path, "graphs/BRAV.ST_last_6d.png")
        draw_mock.assert_called_once()
        # The image goes where the returned path points.
        self.assertTrue(str(draw_mock.call_args.args[-1]).replace("\\", "/").endswith("graphs/BRAV.ST_last_6d.png"))

    def test_plot_recent_history_sanitizes_ticker_for_filename(self):
        history = pd.DataFrame(
            {"Close": [100.0, 105.0, 110.0, 115.0, 120.0, 125.0]},
            index=pd.date_range("2026-01-01", periods=6, freq="D"),
        )

        with patch("weekly_close.report.builder._draw_chart"):
            path = plot_recent_history(history, "BRAV/ST")
        self.assertEqual(path, "graphs/BRAV_ST_last_6d.png")

    def test_plot_recent_history_draws_a_real_chart(self):
        history = pd.DataFrame(
            {"Close": [100.0, 105.0, 103.0, 108.0, 110.0, 112.0]},
            index=pd.date_range("2026-01-01", periods=6, freq="D"),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            graphs = Path(tmpdir) / "graphs"
            with patch("weekly_close.report.builder.GRAPHS_DIR", graphs):
                path = plot_recent_history(history, "TEST.ST")
            self.assertEqual(path, "graphs/TEST.ST_last_6d.png")
            self.assertGreater((graphs / "TEST.ST_last_6d.png").stat().st_size, 0)

    def test_save_report_files_writes_data_markdown_and_html(self):
        from datetime import datetime
        from weekly_close.report.builder import new_report
        from weekly_close.report.model import WeeklyReport

        report = new_report(datetime(2026, 1, 1, 0, 0, 0))
        report.stocks = [StockSnapshot(ticker="TEST.ST", error="no_prices")]
        with tempfile.TemporaryDirectory() as tmpdir:
            output = Path(tmpdir) / "output"
            connection = MagicMock()
            with patch("weekly_close.report.builder.OUTPUT_DIR", output), \
                    patch.dict("os.environ", {"WEEKLY_CLOSE_STATE_PATH": str(output / "seen_news.json")}), \
                    patch("weekly_close.report.builder.save_report_file") as save_mock:
                report_path = save_report_files(connection, report)
            # The week's numbers are stored next to the state, for next week's "What changed".
            self.assertTrue((output / "history" / "2026-01.json").is_file())

            expected_path = output / "weekly_close_2026-01-01_00-00-00.md"
            # resolve(): Windows temp folders can be given as short 8.3 paths.
            self.assertEqual(Path(report_path).resolve(), expected_path.resolve())
            text = expected_path.read_text(encoding="utf-8")
            self.assertIn("## TEST.ST\n\nUnable to fetch price history.", text)
            self.assertIn("<article", expected_path.with_suffix(".html").read_text(encoding="utf-8"))
            self.assertEqual(WeeklyReport.load(expected_path.with_suffix(".json")), report)
            save_mock.assert_called_once_with(
                connection,
                str(expected_path.resolve()),
                text,
                description="Report generated 2026-01-01 00:00:00",
            )

    @patch("weekly_close.report.builder.fetch_stock_data")
    @patch("weekly_close.report.builder.fetch_stock_metrics")
    @patch("weekly_close.report.builder.fetch_ticker_news")
    @patch("weekly_close.report.builder.fetch_basic_ownership_info")
    @patch("weekly_close.report.builder.plot_recent_history")
    def test_build_markdown_section_includes_graph_markdown(
        self,
        plot_mock,
        ownership_mock,
        news_mock,
        metrics_mock,
        stock_data_mock,
    ):
        history_df = pd.DataFrame(
            {"Close": [10.0, 12.0, 14.0, 13.0, 15.0]},
            index=pd.date_range("2026-01-01", periods=5, freq="D"),
        )
        stock_data_mock.return_value = history_df
        metrics_mock.return_value = {
            "pe_ratio": 10.0,
            "forward_pe": 9.0,
            "peg_ratio": 1.2,
            "eps": 1.5,
            "dividend_yield": 0.02,
            "market_cap": 1000000000,
            "beta": 1.1,
            "fifty_two_week_low": 8.0,
            "fifty_two_week_high": 16.0,
            "average_volume": 100000,
            "currency": "SEK",
        }
        news_mock.return_value = []
        ownership_mock.return_value = {
            "institutional_percent": None,
            "insider_percent": None,
            "major_holders": None,
        }
        plot_mock.return_value = "./graphs/TEST.ST_last_5d.png"
        from weekly_close.report.builder import build_markdown_section

        section = build_markdown_section("TEST.ST")
        self.assertIn("### Recent price chart", section)
        self.assertIn("![TEST.ST last 30 days](./graphs/TEST.ST_last_5d.png)", section)
        self.assertIn("**Last close:** 15.00 SEK", section)
        self.assertIn("- Market cap: 1.0B SEK", section)
        self.assertIn("- 52-week range: 8.00 SEK – 16.00 SEK", section)
        self.assertIn("- Dividend yield: 2.00%", section)
        self.assertNotIn("$", section)
        self.assertNotIn("Data availability", section)
        # Ownership with no data is left out instead of printing N/A lines.
        self.assertNotIn("### Ownership", section)


class TestReportResilience(unittest.TestCase):
    """One failing stock or data source must not cost the whole report."""

    @patch("weekly_close.report.builder.fetch_rates", return_value=None)
    @patch("weekly_close.report.builder.load_seen")
    @patch("weekly_close.report.builder._save_seen_safely")
    @patch("weekly_close.report.builder.prefetch_prices")
    @patch("weekly_close.report.builder.collect_watchlist_overview", return_value=([], []))
    @patch("weekly_close.report.builder.collect_registers", side_effect=lambda: Registers(today=date(2026, 12, 6)))
    @patch("weekly_close.report.builder.collect_coming_up", return_value=[])
    @patch("weekly_close.report.builder.fetch_world_markets", side_effect=WorldMarkets)
    @patch("weekly_close.report.builder.collect_week_summary", return_value=[])
    @patch("weekly_close.report.builder.save_report")
    @patch("weekly_close.report.builder.save_report_files")
    @patch("weekly_close.report.builder.collect_indexes", return_value=[])
    @patch("weekly_close.report.builder.collect_stock")
    def test_sections_keep_watchlist_order_when_built_in_parallel(
        self, section_mock, _index, save_files_mock, save_report_mock, *_unused
    ):
        import time
        from weekly_close.report.builder import generate_weekly_report

        def build(ticker, **_options):
            # The first stock finishes last.
            time.sleep(0.2 if ticker == "A.ST" else 0)
            return StockSnapshot(ticker=ticker, error="no_prices")

        section_mock.side_effect = build
        save_files_mock.side_effect = lambda connection, report, audience: report
        tickers = ["A.ST", "B.ST", "C.ST", "D.ST", "E.ST"]
        report = generate_weekly_report(MagicMock(), tickers, include_outlook=False)

        self.assertEqual([stock.ticker for stock in report.stocks], tickers)
        self.assertEqual([c.args[1] for c in save_report_mock.call_args_list], tickers)

    @patch("weekly_close.report.builder.fetch_rates", return_value=None)
    @patch("weekly_close.report.builder.collect_registers", side_effect=lambda: Registers(today=date(2026, 12, 6)))
    @patch("weekly_close.report.builder.prefetch_prices")
    @patch("weekly_close.report.builder.save_report")
    @patch("weekly_close.report.builder.save_report_files")
    @patch("weekly_close.report.builder.collect_indexes")
    @patch("weekly_close.report.builder.collect_stock")
    def test_failing_stock_does_not_abort_the_report(
        self, section_mock, index_mock, save_files_mock, save_report_mock, _prefetch, _registers, _rates
    ):
        from weekly_close.report.builder import generate_weekly_report

        from weekly_close.report.render import render_markdown

        def build(ticker, **_options):
            if ticker == "BAD.ST":
                raise KeyError("Close")
            return StockSnapshot(ticker=ticker, error="no_prices")

        section_mock.side_effect = build
        index_mock.side_effect = RuntimeError("index source down")
        save_files_mock.side_effect = lambda connection, report, audience: render_markdown(report, audience)

        with self.assertLogs("weekly_close", level="INFO") as logs:
            report = generate_weekly_report(MagicMock(), ["BAD.ST", "GOOD.ST"], include_outlook=False)
        output = "\n".join(logs.output)

        self.assertIn("## GOOD.ST\n\nUnable to fetch price history.", report)
        self.assertIn("## BAD.ST", report)
        self.assertIn("could not be processed for this report (KeyError)", report)
        self.assertIn("Index data is unavailable", report)
        self.assertIn("BAD.ST section failed", output)
        # The run ends with one summary line naming what failed.
        self.assertIn("1 built, 1 failed (BAD.ST)", output)
        self.assertIn("overview sections failed: Stockholm indexes and charts", output)
        self.assertEqual(save_report_mock.call_count, 2)

    @patch("weekly_close.report.builder.fetch_earnings_calendar", return_value=[])
    @patch("weekly_close.report.builder.fetch_analyst_recommendations", return_value=[])
    @patch("weekly_close.report.builder.fetch_insider_transactions", return_value=[])
    @patch("weekly_close.report.builder.fetch_basic_ownership_info", return_value={})
    @patch("weekly_close.report.builder.fetch_company_snapshot")
    @patch("weekly_close.report.builder.fetch_ticker_news", return_value=[])
    @patch("weekly_close.report.builder.plot_recent_history", return_value=None)
    @patch("weekly_close.report.builder.fetch_stock_metrics", return_value={})
    @patch("weekly_close.report.builder.fetch_stock_data")
    def test_company_placeholders_are_left_out(self, stock_data_mock, _metrics, _plot, _news, snapshot_mock, *_):
        from weekly_close.report.builder import build_markdown_section

        stock_data_mock.return_value = pd.DataFrame(
            {"Close": [10.0, 11.0]}, index=pd.date_range("2026-01-01", periods=2, freq="D")
        )
        snapshot_mock.return_value = {
            "sector": "N/A",
            "industry": "N/A",
            "country": "N/A",
            "website": "N/A",
            "long_business_summary": "N/A",
        }
        section = build_markdown_section("TEST.ST")
        self.assertNotIn("### Company", section)
        self.assertNotIn("N/A · N/A", section)

        snapshot_mock.return_value = {"sector": "Industrials", "country": "Sweden", "website": "N/A"}
        section = build_markdown_section("TEST.ST")
        self.assertIn("Industrials · Sweden", section)
        self.assertNotIn("Sweden · N/A", section)
class ChartStyleTests(unittest.TestCase):
    def test_colours_follow_direction(self):
        from weekly_close.report.builder import DOWN_COLOR, UP_COLOR, chart_color

        self.assertEqual(chart_color(100.0, 101.0), UP_COLOR)
        self.assertEqual(chart_color(100.0, 100.0), UP_COLOR)
        self.assertEqual(chart_color(100.0, 99.0), DOWN_COLOR)

    def test_title_states_the_change(self):
        from weekly_close.report.builder import chart_title

        self.assertEqual(
            chart_title("SWEC-B.ST", 100.0, 104.12, 30),
            "SWEC-B.ST · +4.1% over the last 30 trading days",
        )
        self.assertEqual(chart_title("X", 0.0, 1.0, 5), "X · last 5 trading days")
def _header(generated: str) -> str:
    from datetime import datetime
    from weekly_close.report.builder import new_report
    from weekly_close.report.render import render_markdown

    return render_markdown(new_report(datetime.strptime(generated, "%Y-%m-%d %H:%M:%S")))


class HeaderTests(unittest.TestCase):
    def test_weekend_report_names_the_week_and_friday(self):
        header = _header("2026-12-06 07:30:00")  # A Sunday.
        self.assertTrue(header.startswith("# The Weekly Close: week 49, 2026\n"))
        self.assertIn("*Prices as of Friday 4 December 2026 · generated 2026-12-06 07:30*", header)

    def test_weekday_report_uses_that_day(self):
        from weekly_close.report.builder import last_trading_day

        self.assertEqual(last_trading_day(date(2026, 12, 2)), date(2026, 12, 2))
        self.assertEqual(last_trading_day(date(2026, 12, 5)), date(2026, 12, 4))

    def test_price_date_is_the_newest_close_in_a_week_that_ends_with_a_holiday(self):
        from weekly_close.report import builder

        histories = {
            "A.ST": pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.DatetimeIndex(["2026-12-22", "2026-12-23"])),
            "B.CO": pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.DatetimeIndex(["2026-12-21", "2026-12-22"])),
            "GONE.ST": None,
            "EMPTY.ST": pd.DataFrame({"Close": [float("nan")]}, index=pd.DatetimeIndex(["2026-12-23"])),
        }
        with patch.object(builder, "fetch_stock_data", lambda ticker, days: histories[ticker]):
            self.assertEqual(builder.latest_price_day(histories, date(2026, 12, 27)), date(2026, 12, 23))
            self.assertEqual(builder.latest_price_day(["GONE.ST"], date(2026, 12, 27)), date(2026, 12, 25))

    def test_iso_week_year_at_new_year(self):
        # 1 January 2027 is a Friday in ISO week 53 of 2026.
        self.assertIn("week 53, 2026", _header("2027-01-01 08:00:00"))


class TestOutlookRendering(unittest.TestCase):
    def _section(self, **stock):
        from weekly_close.report.render import render_stock_markdown

        return render_stock_markdown(StockSnapshot(ticker="X.ST", last_close=1.0, outlook_requested=True, **stock))

    def test_renders_the_four_fields_and_skips_empty_ones(self):
        text = self._section(outlook=Outlook(summary="Calm week.", strengths="", risks="Two. Risks.", outlook="Watch Q4."))
        self.assertIn("### AI outlook\n\n**Summary:** Calm week.", text)
        self.assertNotIn("**Strengths:**", text)
        self.assertIn("**Risks:**\nTwo. Risks.", text)
        self.assertIn("**Outlook:**\nWatch Q4.", text)

    def test_unavailable_outlook_says_so(self):
        self.assertIn("AI outlook unavailable right now.", self._section(outlook=None))


class GoldenReportTests(unittest.TestCase):
    """A whole report from fixed offline data, compared with saved files.

    The golden Markdown was produced by the builder before the report was
    split into data and templates, so this proves the split changed nothing
    a reader sees. After an intended change to the report, regenerate with
    ``python tests/report_fixture.py``.
    """

    def test_markdown_matches_the_golden_file_and_data_round_trips(self):
        import sys

        sys.path.insert(0, str(Path(__file__).parent))
        import report_fixture as fx
        from weekly_close.report.builder import generate_weekly_report
        from weekly_close.report.model import WeeklyReport
        from weekly_close.report.render import render_markdown

        with tempfile.TemporaryDirectory() as tmp:
            fx.seed_seen_news(tmp)
            fx.seed_history(tmp)
            with fx.offline_report(tmp), self.assertLogs("weekly_close", level="INFO"):
                path = Path(generate_weekly_report(MagicMock(), list(fx.TICKERS), include_outlook=True))
            markdown = path.read_text(encoding="utf-8")
            data = WeeklyReport.load(path.with_suffix(".json"))
            html = path.with_suffix(".html").read_text(encoding="utf-8")

        golden = Path(__file__).parent / "data" / "golden_report.md"
        self.maxDiff = None
        self.assertEqual(markdown, golden.read_text(encoding="utf-8"))
        # The saved data renders to the same Markdown.
        self.assertEqual(render_markdown(data), markdown)
        self.assertEqual(html.count("<article "), len(fx.TICKERS))
        self.assertIn("Sweco wins &lt;big&gt; contract", html)
        self.assertIn("<h2>Signals this week</h2>", html)


class TestRunTimeLimits(unittest.TestCase):
    """A stuck source or stock is skipped after its time limit instead of stalling the run."""

    @patch("weekly_close.report.builder.STAGE_SECONDS", 0.2)
    @patch("weekly_close.report.builder.STOCK_SECONDS", 0.2)
    @patch("weekly_close.report.builder.fetch_rates", return_value=None)
    @patch("weekly_close.report.builder.load_seen")
    @patch("weekly_close.report.builder._save_seen_safely")
    @patch("weekly_close.report.builder.prefetch_prices")
    @patch("weekly_close.report.builder.collect_watchlist_overview", return_value=([], []))
    @patch("weekly_close.report.builder.collect_registers", side_effect=lambda: Registers(today=date(2026, 12, 6)))
    @patch("weekly_close.report.builder.collect_coming_up", return_value=[])
    @patch("weekly_close.report.builder.fetch_world_markets", side_effect=WorldMarkets)
    @patch("weekly_close.report.builder.collect_week_summary", return_value=[])
    @patch("weekly_close.report.builder.collect_indexes")
    @patch("weekly_close.report.builder.collect_stock")
    @patch("weekly_close.report.builder.latest_price_day", new=lambda tickers, today: today)
    def test_stuck_index_charts_and_stock_are_skipped(self, stock_mock, index_mock, *_unused):
        import threading
        import time
        from weekly_close import run_summary
        from weekly_close.report.builder import collect_report

        release = threading.Event()
        self.addCleanup(release.set)
        index_mock.side_effect = lambda: release.wait(10)

        def build(ticker, **_options):
            if ticker == "STUCK.ST":
                release.wait(10)
            return StockSnapshot(ticker=ticker, error="no_prices")

        stock_mock.side_effect = build
        started = time.monotonic()
        with self.assertLogs("weekly_close", level="INFO") as logs, run_summary.tracking():
            report = collect_report(["OK.ST", "STUCK.ST"], include_outlook=False)
        output = "\n".join(logs.output)

        self.assertLess(time.monotonic() - started, 5)
        self.assertTrue(report.indexes_failed)
        self.assertEqual(report.indexes, [])
        self.assertEqual([stock.ticker for stock in report.stocks], ["OK.ST", "STUCK.ST"])
        self.assertEqual(report.stocks[1].error, "TimeoutError")
        self.assertIn("Stockholm indexes and charts...", output)  # progress line before each stage
        self.assertIn("overview sections failed: Stockholm indexes and charts", output)
        self.assertIn("1 built, 1 failed (STUCK.ST)", output)
