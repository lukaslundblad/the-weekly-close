import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from weekly_close.report.builder import collect_watchlist_overview
from weekly_close.report.model import (
    IndexSnapshot,
    OverviewRow,
    Performance,
    StockSnapshot,
    WeeklyReport,
)
from weekly_close.report.render import price_series, render_html, summary_beside_figures
from weekly_close.report.sparkline import sparkline_points, sparkline_svg
from weekly_close.web.__main__ import main
from weekly_close.web.site import add_edition, build_site, load_editions, open_edition, week_slug


def _report(week: int, closes=(100.0, 101.0, 99.0, 104.0)) -> WeeklyReport:
    report = WeeklyReport(
        generated=f"2026-12-{week - 42:02d} 07:30:00",
        week=week,
        week_year=2026,
        prices_as_of="2026-12-04",
        week_summary=[f"**Markets this week:** OMXS30 +{week / 100:.2f}%."],
        indexes=[IndexSnapshot("Sweden", "OMXS30", "^OMX", Performance(0.01, 0.02, 0.03), "graphs/^OMX_last_30d.png")],
    )
    report.overview.append(
        OverviewRow(
            ticker="ABC.ST",
            last=closes[-1],
            currency="SEK",
            one_week=0.01,
            six_months=0.04,
            dates=[f"2026-12-0{day}" for day in range(1, len(closes) + 1)],
            closes=list(closes),
        )
    )
    report.stocks.append(
        StockSnapshot(ticker="ABC.ST", currency="SEK", last_close=closes[-1], chart="graphs/ABC.ST_last_30d.png")
    )
    return report


def _save_run(folder: Path, report: WeeklyReport, with_charts: bool = True) -> Path:
    if with_charts:
        (folder / "graphs").mkdir(exist_ok=True)
        (folder / "graphs" / "ABC.ST_last_30d.png").write_bytes(b"png")
    return report.save(folder / f"weekly_close_week{report.week}.json")


def _without_tips(page: str) -> str:
    """The page without beginner mode's "i" buttons, which sit inside headings and labels."""
    return re.sub(r'<button type="button" class="tip".*?</button>', "", page)


class SparklineTests(unittest.TestCase):
    def test_points_span_the_box_with_the_high_on_top(self):
        points = sparkline_points([1.0, 3.0, 2.0])
        self.assertEqual(points[0], (2.0, 22.0))
        self.assertEqual(points[1], (50.0, 2.0))
        self.assertEqual(points[-1][0], 98.0)

    def test_long_series_are_downsampled_keeping_the_ends(self):
        points = sparkline_points([float(value) for value in range(500)])
        self.assertEqual(len(points), 60)
        self.assertEqual(points[-1], (98.0, 2.0))

    def test_direction_class_and_label(self):
        self.assertIn('class="spark up"', sparkline_svg([1, 2], "ABC <b>"))
        self.assertIn('class="spark down"', sparkline_svg([2, 1]))
        self.assertIn('class="spark flat"', sparkline_svg([2, 2]))
        self.assertIn('aria-label="ABC &lt;b&gt;"', sparkline_svg([1, 2], "ABC <b>"))

    def test_too_short_is_empty(self):
        self.assertEqual(sparkline_svg([1.0]), "")
        self.assertEqual(sparkline_svg(None), "")


class SummaryTests(unittest.TestCase):
    def test_what_the_figures_show_is_not_said_again(self):
        report = _report(49)
        report.week_summary += ["**Your watchlist:** 1 of 1 stock rose this week.", "**Over six months:** ABC.ST leads."]
        self.assertEqual(summary_beside_figures(report), ["**Over six months:** ABC.ST leads."])
        report.indexes, report.overview = [], []
        self.assertEqual(len(summary_beside_figures(report)), 3)


class OverviewSeriesTests(unittest.TestCase):
    def test_rows_carry_their_daily_closes(self):
        history = pd.DataFrame(
            {"Close": [100.0, 101.123456, 102.0]}, index=pd.date_range("2026-06-01", periods=3, freq="B")
        )
        with patch("weekly_close.report.builder.fetch_stock_data", return_value=history), patch(
            "weekly_close.report.builder.fetch_stock_metrics", return_value={"currency": "SEK"}
        ):
            rows, _ = collect_watchlist_overview(["ABC.ST"])
        self.assertEqual(rows[0].dates, ["2026-06-01", "2026-06-02", "2026-06-03"])
        self.assertEqual(rows[0].closes, [100.0, 101.1235, 102.0])

    def test_closes_survive_the_json_round_trip(self):
        report = _report(49)
        self.assertEqual(WeeklyReport.from_json(report.to_json()).overview[0].closes, report.overview[0].closes)

    def test_desktop_page_shows_sparklines_only_with_data(self):
        report = _report(49)
        self.assertIn("<th>6-month trend</th>", render_html(report))
        self.assertIn('<svg class="spark up"', render_html(report))
        report.overview[0].closes = []
        self.assertNotIn("6-month trend", render_html(report))

    def test_price_series_skips_rows_without_matching_dates(self):
        report = _report(49)
        self.assertEqual(price_series(report)[0]["anchor"], "abcst")
        report.overview[0].dates = []
        self.assertEqual(price_series(report), [])


class SiteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.site = self.tmp / "site"
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_week_slug_is_zero_padded(self):
        self.assertEqual(week_slug(_report(49)), "2026-49")
        report = _report(49)
        report.week = 3
        self.assertEqual(week_slug(report), "2026-03")

    def test_add_edition_copies_data_and_existing_charts(self):
        with self.assertLogs("weekly_close.web.site", "WARNING"):
            week_dir = add_edition(_save_run(self.run_dir, _report(49)), self.site)
        self.assertEqual(week_dir, self.site / "2026-49")
        self.assertTrue((week_dir / "graphs" / "ABC.ST_last_30d.png").is_file())
        stored = WeeklyReport.load(week_dir / "report.json")
        self.assertEqual(stored.stocks[0].chart, "graphs/ABC.ST_last_30d.png")
        self.assertIsNone(stored.indexes[0].chart)  # the ^OMX chart file was missing

    def test_charts_outside_the_report_folder_are_not_copied(self):
        report = _report(49)
        report.stocks[0].chart = "../secret.png"
        (self.tmp / "secret.png").write_bytes(b"x")
        with self.assertLogs("weekly_close.web.site", "WARNING"):
            week_dir = add_edition(_save_run(self.run_dir, report), self.site)
        self.assertIsNone(WeeklyReport.load(week_dir / "report.json").stocks[0].chart)

    def test_rerun_in_the_same_week_replaces_it(self):
        with self.assertLogs("weekly_close.web.site", "WARNING"):
            add_edition(_save_run(self.run_dir, _report(49)), self.site)
            (self.site / "2026-49" / "stale.txt").write_text("old")
            add_edition(_save_run(self.run_dir, _report(49, closes=(1.0, 2.0))), self.site)
        self.assertFalse((self.site / "2026-49" / "stale.txt").exists())
        self.assertEqual(len(load_editions(self.site)), 1)

    def test_build_writes_pages_archive_and_latest(self):
        with self.assertLogs("weekly_close.web.site", "WARNING"):
            for week in (47, 49, 48):
                add_edition(_save_run(self.run_dir, _report(week)), self.site)
        (self.site / "notes").mkdir()  # not a week folder: ignored
        editions = build_site(self.site)
        self.assertEqual([edition.slug for edition in editions], ["2026-49", "2026-48", "2026-47"])

        archive = (self.site / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="2026-49/index.html">Latest: week 49, 2026</a>', archive)
        self.assertLess(archive.index('href="2026-48/index.html"'), archive.index('href="2026-47/index.html"'))
        self.assertIn('<meta name="robots" content="noindex, nofollow">', archive)

        middle = (self.site / "2026-48" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="../2026-47/index.html" rel="prev">&larr; Week 47</a>', middle)
        self.assertIn('<a href="../2026-49/index.html" rel="next">Week 49 &rarr;</a>', middle)
        self.assertIn('<a href="../index.html">All editions</a>', middle)
        self.assertIn('<svg class="spark up"', middle)
        series = middle.split('<script type="application/json" id="price-series">')[1].split("</script>")[0]
        self.assertEqual(json.loads(series)[0]["closes"], [100.0, 101.0, 99.0, 104.0])
        self.assertIn("function draw(", middle)

        feed = (self.site / "feed.xml").read_text(encoding="utf-8")
        self.assertLess(feed.index("<title>Week 49, 2026</title>"), feed.index("<title>Week 47, 2026</title>"))
        self.assertIn('href="feed.xml"', archive)

        newest = (self.site / "2026-49" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('rel="next"', newest)
        self.assertIn("url=../2026-49/index.html", (self.site / "latest" / "index.html").read_text(encoding="utf-8"))

    def test_series_cannot_break_out_of_the_script_tag(self):
        report = _report(49)
        report.overview[0].ticker = "</script><b>X"
        with self.assertLogs("weekly_close.web.site", "WARNING"):
            add_edition(_save_run(self.run_dir, report), self.site)
        page = build_site(self.site) and (self.site / "2026-49" / "index.html").read_text(encoding="utf-8")
        series = page.split('id="price-series">')[1].split("</script>")[0]
        self.assertEqual(json.loads(series)[0]["ticker"], "</script><b>X")

    def test_open_edition_adds_builds_and_opens_the_newest_week_from_disk(self):
        opened = []
        with self.assertLogs("weekly_close.web.site", "WARNING"):
            add_edition(_save_run(self.run_dir, _report(48)), self.site)
            page = open_edition(_save_run(self.run_dir, _report(49)), self.site, opener=opened.append)
        self.assertEqual(page, (self.site / "2026-49" / "index.html").resolve())
        self.assertEqual(opened, [page.as_uri()])
        # Every link names an index.html, so the pages work opened from disk (file://).
        for html in self.site.rglob("index.html"):
            for href in re.findall(r'href="([^"#]+)"', html.read_text(encoding="utf-8")):
                if not href.startswith(("http", "mailto:")):
                    self.assertFalse(href.endswith("/"), f"{html}: {href}")

    def test_open_edition_on_an_empty_site_opens_nothing(self):
        opened = []
        self.assertIsNone(open_edition(None, self.site, opener=opened.append))
        self.assertEqual(opened, [])

    def test_site_notice_is_a_banner_on_every_page_only_when_set(self):
        add_edition(_save_run(self.run_dir, _report(49)), self.site)
        pages = [self.site / "index.html", self.site / "2026-49" / "index.html", self.site / "dashboard" / "index.html"]
        with patch.dict("os.environ", {"WEEKLY_CLOSE_SITE_NOTICE": "Demo <sample> data"}):
            build_site(self.site)
        for page in pages:
            self.assertIn('<p class="site-notice" role="note">Demo &lt;sample&gt; data</p>', page.read_text(encoding="utf-8"))
        with patch.dict("os.environ", {"WEEKLY_CLOSE_SITE_NOTICE": ""}):
            build_site(self.site)
        for page in pages:
            self.assertNotIn('class="site-notice"', page.read_text(encoding="utf-8"))

    def test_empty_site_builds_an_empty_archive(self):
        self.assertEqual(build_site(self.site), [])
        self.assertIn("No editions yet.", (self.site / "index.html").read_text(encoding="utf-8"))
        self.assertFalse((self.site / "latest").exists())

    def test_command_adds_a_report_and_prints_the_site(self):
        data = _save_run(self.run_dir, _report(49))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(data.with_suffix(".md")), "--site", str(self.site)])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), str(self.site.resolve()))
        self.assertTrue((self.site / "2026-49" / "index.html").is_file())

    def test_command_without_reports_fails_cleanly(self):
        err = io.StringIO()
        with redirect_stderr(err), patch("weekly_close.web.__main__.latest_report_data", return_value=None):
            self.assertEqual(main(["--site", str(self.site)]), 1)
        self.assertIn("No report found", err.getvalue())


if __name__ == "__main__":
    unittest.main()


class TestStockCards(unittest.TestCase):
    """The web edition leads each stock with a card; the desktop page keeps the full section."""

    def _card_report(self):
        from weekly_close.report.model import Score

        report = _report(49)
        stock = report.stocks[0]
        stock.name = "ABC AB"
        stock.signals = ["Insider purchase: CEO A bought 1.0M SEK of shares on 2 Dec."]
        stock.changes, stock.changes_since = ["P/E fell from 20.0 to 17.0."], "week 48"
        stock.scorecard = [Score("Value", 4, 3), Score("Quality", None), Score("Momentum", 2, 2)]
        report.stocks.append(StockSnapshot(ticker="BAD.ST", error="no_prices"))
        return report

    def test_card_leads_with_headline_scorecard_and_signals(self):
        from weekly_close.report.render import render_web_edition

        page = render_web_edition(self._card_report())
        card = page[page.index('<article id="stock-abcst" class="card">'):]
        card = card[: card.index("</article>")]

        self.assertIn('<h2>ABC AB</h2>\n<span class="ticker">ABC.ST</span>', card)
        self.assertIn('<svg class="spark up" width="320" height="48"', card)
        # The headline is this week's first signal; the details are folded below.
        self.assertLess(card.index("What changed"), card.index("Scorecard"))
        self.assertIn("<p>Insider purchase: CEO A bought 1.0M SEK of shares on 2 Dec.</p>", card)
        self.assertIn('aria-label="4 of 5, up from 3"', card)
        self.assertIn('<span class="move up" aria-hidden="true">↑</span>', card)
        self.assertIn('aria-label="2 of 5"', card)
        self.assertIn("not ranked", card)
        # Filled up to the score.
        self.assertIn('aria-label="2 of 5"><i class="on"></i><i class="on"></i><i></i><i></i><i></i>', card)
        self.assertIn("<h3>Metrics</h3>", card[card.index("<details"):])
        # The full section's own article and heading are not repeated inside the card.
        self.assertEqual(card.count("<article"), 1)
        self.assertNotIn("<h2>ABC.ST</h2>", card)

    def test_card_shows_the_thesis_and_sector_lens_on_its_face(self):
        from weekly_close.report.model import LensFigure, SectorLens, Thesis, ThesisCheck
        from weekly_close.report.render import render_web_edition

        report = self._card_report()
        stock = report.stocks[0]
        stock.thesis = Thesis(text="margin recovery", checks=[ThesisCheck("operating margin 9.1% (rule: > 6.0%)", True)], holds=True)
        stock.sector_lens = SectorLens(
            kind="investment", source_title="Q3 report", source_day="2026-10-17",
            figures=[LensFigure("nav_per_share", "Net asset value per share", "currency", 333.0, "SEK 333 per share")],
            price_to_nav=-0.1,
        )
        page = _without_tips(render_web_edition(report))
        card = page[page.index('<article id="stock-abcst" class="card">'):]
        card = card[: card.index("</article>")]
        face, folded = card[: card.index("<details")], card[card.index("<details"):]
        self.assertIn("<h3>Your thesis: Holds</h3>", face)
        self.assertIn("<em>margin recovery</em>", face)
        self.assertIn("Sector lens", face)
        self.assertIn("a 10.0% discount to NAV", face)
        # Shown on the card face, so not repeated in the folded details; the lens keeps its quotes there.
        self.assertNotIn("Your thesis", folded)
        self.assertNotIn("<h3>Scorecard</h3>", folded)
        self.assertIn("SEK 333 per share", folded)

    def test_stock_without_prices_gets_a_plain_card(self):
        from weekly_close.report.render import render_web_edition

        page = render_web_edition(self._card_report())
        card = page[page.index('<article id="stock-badst" class="card">'):]
        self.assertIn("No prices this week.", card[: card.index("</article>")])

    def test_two_minute_summary_leads_and_is_never_silently_missing(self):
        from weekly_close.report.render import render_web_edition

        report = self._card_report()
        report.week_summary = ["**Best and worst week:** ABC.ST +2.00%, BAD.ST -1.00%."]
        page = render_web_edition(report)
        self.assertIn('<dt>Best and worst week</dt><dd>ABC AB <span class="up">+2.00%</span>, BAD.ST', page)
        self.assertLess(page.index("The week in two minutes"), page.index("Signals this week"))
        report.week_summary = []
        self.assertIn("The summary could not be built for this edition.", render_web_edition(report))

    def test_card_leaves_out_missing_metrics_and_a_stand_in_outlook(self):
        from weekly_close.report.model import Outlook
        from weekly_close.report.render import render_web_edition

        report = self._card_report()
        stock = report.stocks[0]
        stock.metrics.pe_ratio = 12.0
        stock.outlook_requested = True
        stock.outlook = Outlook(summary="Automated fallback outlook for ABC.ST: neutral momentum detected.")
        page = _without_tips(render_web_edition(report))
        self.assertIn("<li><span>P/E ratio</span><span>12.00</span></li>", page)
        self.assertNotIn("<li><span>EV/EBIT</span>", page)
        self.assertRegex(page, "Not available: .*EV/EBIT")
        self.assertNotIn("AI outlook", page)

    def test_ai_summary_is_on_the_card_and_the_rest_folded(self):
        from weekly_close.report.model import Outlook
        from weekly_close.report.render import render_web_edition

        report = self._card_report()
        stock = report.stocks[0]
        stock.outlook_requested = True
        stock.outlook = Outlook(summary="Margins are <rising>.", strengths="Low debt.", risks="Weak demand.")
        page = render_web_edition(report)
        face, folded = page[page.index('class="card"'):].split("<details", 1)
        self.assertIn('AI summary <span class="hint">can be wrong</span>', face)
        self.assertIn("<p>Margins are &lt;rising&gt;.</p>", face)
        self.assertNotIn("Low debt.", face)
        self.assertIn("<h3>AI outlook</h3>", folded)
        self.assertIn("Low debt.", folded)
        self.assertEqual(page.count("Margins are"), 1)

    def test_prices_before_the_close_say_so(self):
        from weekly_close.report.render import prices_line

        report = _report(49)
        report.generated, report.prices_as_of = "2026-12-22 12:52:10", "2026-12-22"
        self.assertEqual(prices_line(report), "Prices at 12:52 on Tuesday 22 December 2026, before the close")
        report.generated = "2026-12-22 19:00:00"
        self.assertEqual(prices_line(report), "Prices as of Tuesday 22 December 2026")

    def test_every_world_market_has_a_place(self):
        from weekly_close.report.model import WorldMarkets, WorldMove
        from weekly_close.report.render import market_columns
        from weekly_close.world import WORLD_MARKETS

        symbols = [market.symbol for market in WORLD_MARKETS] + ["NEW=X"]
        world = WorldMarkets(moves=[WorldMove(s, s, "percent", "", 1.0, None, None, None, None) for s in symbols])
        shown = [move.symbol for column in market_columns(world) for group in column for move in group.moves]
        self.assertEqual(sorted(shown), sorted(symbols))

    def test_quiet_calendar_names_the_next_reports(self):
        from weekly_close.report.render import next_reports

        report = _report(49)
        report.stocks[0].earnings = ["Next report: 2027-01-22 (EPS estimate 2.83)"]
        self.assertEqual([event.day for event in next_reports(report)], ["2027-01-22"])

    def test_desktop_page_keeps_the_full_sections(self):
        page = render_html(self._card_report())
        self.assertNotIn('class="card"', page)
        self.assertIn('<article id="stock-abcst"><h2>ABC.ST</h2>', page)

    def test_headline_falls_back_to_changes_context_then_a_quiet_week(self):
        from weekly_close.report.render import QUIET_WEEK, headline

        stock = StockSnapshot(ticker="A")
        self.assertEqual(headline(stock), QUIET_WEEK)
        stock.context = ["Near the top of its 52-week range."]
        self.assertEqual(headline(stock), "Near the top of its 52-week range.")
        stock.changes = ["ROIC rose from 10.0% to 12.0%."]
        self.assertEqual(headline(stock), "ROIC rose from 10.0% to 12.0%.")
