import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import pandas as pd
from reports.report_generator import format_currency, format_percentage, plot_recent_history, save_markdown_report


class TestReportGenerator(unittest.TestCase):
    def test_format_currency(self):
        self.assertEqual(format_currency(1234.5), "$1,234.50")
        self.assertEqual(format_currency(None), "N/A")

    def test_format_percentage(self):
        self.assertEqual(format_percentage(0.02), "2.00%")
        self.assertEqual(format_percentage(2.0), "2.00%")
        self.assertEqual(format_percentage(None), "N/A")

    @patch("reports.report_generator.fetch_stock_data")
    @patch("reports.report_generator.fetch_stock_metrics")
    def test_build_markdown_section_without_history(self, metrics_mock, history_mock):
        history_mock.return_value = None
        metrics_mock.return_value = {}
        from reports.report_generator import build_markdown_section

        section = build_markdown_section("TEST.ST")
        self.assertIn("Unable to fetch price history", section)

    def test_plot_recent_history_returns_relative_graph_path(self):
        history = pd.DataFrame(
            {"Close": [100.0, 105.0, 110.0, 115.0, 120.0, 125.0]},
            index=pd.date_range("2026-01-01", periods=6, freq="D"),
        )

        fake_fig = MagicMock()
        fake_ax = MagicMock()
        fake_pyplot = types.SimpleNamespace(subplots=MagicMock(return_value=(fake_fig, fake_ax)), close=MagicMock())
        fake_matplotlib = types.SimpleNamespace(pyplot=fake_pyplot)

        sys.modules["matplotlib"] = fake_matplotlib
        sys.modules["matplotlib.pyplot"] = fake_pyplot
        try:
            path = plot_recent_history(history, "BRAV.ST")
            self.assertEqual(path, "graphs/BRAV.ST_last_6d.png")
            fake_pyplot.subplots.assert_called_once()
            fake_fig.savefig.assert_called_once()
        finally:
            sys.modules.pop("matplotlib", None)
            sys.modules.pop("matplotlib.pyplot", None)

    def test_plot_recent_history_sanitizes_ticker_for_filename(self):
        history = pd.DataFrame(
            {"Close": [100.0, 105.0, 110.0, 115.0, 120.0, 125.0]},
            index=pd.date_range("2026-01-01", periods=6, freq="D"),
        )

        fake_fig = MagicMock()
        fake_ax = MagicMock()
        fake_pyplot = types.SimpleNamespace(subplots=MagicMock(return_value=(fake_fig, fake_ax)), close=MagicMock())
        fake_matplotlib = types.SimpleNamespace(pyplot=fake_pyplot)

        sys.modules["matplotlib"] = fake_matplotlib
        sys.modules["matplotlib.pyplot"] = fake_pyplot
        try:
            path = plot_recent_history(history, "BRAV/ST")
            self.assertEqual(path, "graphs/BRAV_ST_last_6d.png")
        finally:
            sys.modules.pop("matplotlib", None)
            sys.modules.pop("matplotlib.pyplot", None)

    def test_save_markdown_report_writes_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmpdir)
                connection = MagicMock()
                with patch("reports.report_generator.save_report_file") as save_mock:
                    report_path = save_markdown_report(connection, "Hello report", "2026-01-01 00:00:00")

                expected_path = Path(tmpdir) / "reports" / "daily_report_2026-01-01_00-00-00.md"
                self.assertEqual(Path(report_path), expected_path)
                self.assertTrue(expected_path.exists())
                self.assertEqual(expected_path.read_text(encoding="utf-8"), "Hello report")
                save_mock.assert_called_once()
                save_mock.assert_called_with(
                    connection,
                    str(expected_path.resolve()),
                    "Hello report",
                    description="Daily report generated 2026-01-01 00:00:00",
                )
            finally:
                os.chdir(old_cwd)

    @patch("reports.report_generator.fetch_stock_data")
    @patch("reports.report_generator.fetch_stock_metrics")
    @patch("reports.report_generator.fetch_history")
    @patch("reports.report_generator.fetch_ticker_news")
    @patch("reports.report_generator.fetch_basic_ownership_info")
    @patch("reports.report_generator.plot_recent_history")
    def test_build_markdown_section_includes_graph_markdown(
        self,
        plot_mock,
        ownership_mock,
        news_mock,
        history_mock,
        metrics_mock,
        stock_data_mock,
    ):
        history_df = pd.DataFrame(
            {"Close": [10.0, 12.0, 14.0, 13.0, 15.0]},
            index=pd.date_range("2026-01-01", periods=5, freq="D"),
        )
        stock_data_mock.return_value = history_df
        history_mock.return_value = history_df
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
        }
        news_mock.return_value = []
        ownership_mock.return_value = {
            "institutional_percent": None,
            "insider_percent": None,
            "major_holders": None,
        }
        plot_mock.return_value = "./graphs/TEST.ST_last_5d.png"
        from reports.report_generator import build_markdown_section

        section = build_markdown_section("TEST.ST")
        self.assertIn("### Recent price chart", section)
        self.assertIn("![TEST.ST last 30 days](./graphs/TEST.ST_last_5d.png)", section)
