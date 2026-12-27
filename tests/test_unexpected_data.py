"""Whatever a source answers, the report is still built, with the odd part left out."""
import json
import logging
import tempfile
import unittest
from dataclasses import fields, is_dataclass
from datetime import date, datetime, UTC
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from report_fixture import offline_report
from weekly_close import run_summary
from weekly_close.fi_registers import Registers
from weekly_close.report import builder
from weekly_close.report.clean import clean
from weekly_close.report.model import OverviewRow, StockSnapshot, WeeklyReport, WorldMove
from weekly_close.report.render import (
    render_archive,
    render_email_html,
    render_email_text,
    render_html,
    render_markdown,
    render_web_edition,
)
from weekly_close.web.site import build_site

NAN = float("nan")
ODD_ANSWERS = {
    "an error": RuntimeError("down"),
    "nothing": None,
    "text": "<html>busy</html>",
    "a number": 7,
    "a list of text": ["x", None],
    "a table": pd.DataFrame({"a": [1, 2]}),
    "wrong fields": {"name": 5, "pe_ratio": "Infinity", "currency": ["SEK"], "beta": NAN, "roic": "high"},
}
# Every function the report gets outside data from.
STOCK_SOURCES = (
    "fetch_stock_metrics", "fetch_fundamentals", "fetch_momentum", "fetch_beta", "fetch_ticker_news", "fetch_company_snapshot",
    "fetch_company_press_releases", "fetch_yahoo_press_releases", "fetch_company_page_releases",
    "fetch_basic_ownership_info",
    "fetch_insider_transactions",
    "fetch_analyst_recommendations", "fetch_earnings_calendar", "fetch_estimates", "fetch_dividends", "fetch_peers", "fetch_next_report",
    "latest_results", "generate_ai_outlook", "fetch_first_look",
)
OTHER_SOURCES = ("announced_reports", "stocks_seen_before", "fetch_world_markets", "fetch_rates", "collect_registers", "load_watchlist", "load_seen", "save_seen")


def _history(days=140, step=0.5):
    index = pd.bdate_range(end="2026-12-04", periods=days)
    return pd.DataFrame({"Close": [100 + step * n for n in range(days)], "Volume": [1000] * days}, index=index)


def _render_all(report):
    render_email_html(report)
    render_email_text(report)
    render_archive([])
    for audience in ("standard", "beginner"):
        render_markdown(report, audience)
        render_html(report, audience)
        page = render_web_edition(report, audience=audience)
    return page


class UnexpectedDataTests(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def _collect(self, **odd):
        """A two-stock report where the sources in ``odd`` give odd answers and the rest have nothing to say."""
        quiet = {name: {} for name in STOCK_SOURCES}
        quiet.update(
            fetch_stock_metrics={"currency": "SEK"}, fetch_company_snapshot={"name": "ABC AB"}, fetch_momentum=0.1, fetch_beta=1.0,
            fetch_estimates=None, fetch_dividends=None, fetch_peers=None, fetch_next_report=None, latest_results=None, fetch_first_look=None, stocks_seen_before={"OLD.ST"}, fetch_ticker_news=[], fetch_company_press_releases=[],
            fetch_yahoo_press_releases=[], fetch_company_page_releases=[], fetch_insider_transactions=[], fetch_analyst_recommendations=[], fetch_earnings_calendar=[],
            generate_ai_outlook={"Summary": "s", "Strengths": "", "Risks": "", "Outlook": ""},
            collect_registers=Registers(today=date(2026, 12, 6)), load_watchlist=[], save_seen=None,
        )
        quiet.update({name: quiet.get(name) for name in OTHER_SOURCES if name not in quiet})
        quiet.update(fetch_rates=None, fetch_world_markets=builder.WorldMarkets(), load_seen=builder.SeenNews())
        filings = odd.pop("us_cfo", None)
        quiet.update(odd)
        stack = [patch.object(builder, "fetch_index_data", return_value=_history()),
                 patch.object(builder, "plot_recent_history", return_value=None),
                 patch.object(builder, "prefetch_prices"), patch("weekly_close.us_cfo.start", return_value=filings), patch.object(builder, "save_registers_state")]
        if "fetch_stock_data" not in odd:
            stack.append(patch.object(builder, "fetch_stock_data", return_value=_history()))
        for name, answer in quiet.items():
            if callable(answer) or isinstance(answer, Exception):
                stack.append(patch.object(builder, name, side_effect=answer))
            else:
                stack.append(patch.object(builder, name, return_value=answer))
        for item in stack:
            item.start()
        try:
            with run_summary.tracking():
                return builder.collect_report(["ABC.ST", "XYZ.ST"], include_outlook=True)
        finally:
            for item in stack:
                item.stop()

    def test_an_odd_list_of_us_purchases_leaves_the_rest_in(self):
        for kind, answer in ODD_ANSWERS.items():
            with self.subTest(answer=kind):
                report = self._collect(us_cfo=Mock(**{"result.side_effect" if callable(answer) or isinstance(answer, Exception) else "result.return_value": answer}))
                self.assertEqual([s.ticker for s in report.stocks], ["ABC.ST", "XYZ.ST"])
                render_web_edition(report)

    def test_any_odd_answer_about_a_stock_leaves_the_stock_in(self):
        for source in STOCK_SOURCES:
            for kind, answer in ODD_ANSWERS.items():
                with self.subTest(source=source, answer=kind):
                    report = self._collect(**{source: answer})
                    self.assertEqual([stock.error for stock in report.stocks], [None, None])
                    self.assertTrue(report.week_summary[0].startswith("**Markets this week:**"))
                    _render_all(report)

    def test_any_odd_answer_from_another_source_leaves_the_report_in(self):
        for source in OTHER_SOURCES:
            for kind, answer in ODD_ANSWERS.items():
                with self.subTest(source=source, answer=kind):
                    report = self._collect(**{source: answer})
                    self.assertEqual([stock.error for stock in report.stocks], [None, None])
                    _render_all(report)

    def test_one_stock_with_odd_prices_leaves_the_other(self):
        for kind, answer in ODD_ANSWERS.items():
            def fetch(ticker, days, answer=answer):
                if ticker == "ABC.ST":
                    return _history()
                if isinstance(answer, Exception):
                    raise answer
                return answer

            with self.subTest(answer=kind):
                report = self._collect(fetch_stock_data=fetch)
                self.assertTrue(report.stocks[0].has_prices)
                self.assertFalse(report.stocks[1].has_prices)
                text = "\n".join(report.week_summary)
                self.assertIn("1 of 1 stock rose", text)
                self.assertIn("**No price data this week:** XYZ.ST.", text)
                _render_all(report)

    def test_yahoo_is_asked_only_without_releases_on_cision(self):
        release = {"title": "Order", "link": "https://x", "pubDate": datetime.now(UTC).isoformat()}
        with_cision = self._collect(fetch_company_press_releases=[release], fetch_yahoo_press_releases=RuntimeError("x"))
        self.assertEqual([len(stock.press_releases) for stock in with_cision.stocks], [1, 1])
        self.assertNotIn("ABC.ST: press releases", with_cision.problems)
        without = self._collect(fetch_yahoo_press_releases=[release])
        self.assertEqual([stock.press_releases[0].title for stock in without.stocks], ["Order", "Order"])

    def test_yahoo_is_asked_when_cision_only_has_releases_from_years_ago(self):
        left_cision = {"title": "Old", "link": "https://x", "pubDate": "2008-08-18T15:46:54+00:00"}
        release = {"title": "Order", "link": "https://y", "pubDate": datetime.now(UTC).isoformat()}
        report = self._collect(fetch_company_press_releases=[left_cision], fetch_yahoo_press_releases=[release])
        self.assertEqual([[r.title for r in stock.press_releases] for stock in report.stocks], [["Order"], ["Order"]])

    def test_the_reader_is_told_what_is_missing(self):
        report = self._collect(fetch_ticker_news=RuntimeError("down"))
        self.assertIn("ABC.ST: news", report.problems)
        self.assertIn("Missing from this edition", _render_all(report))


class CleanTests(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_values_are_converted_or_dropped(self):
        stock = StockSnapshot(ticker="ABC.ST")
        stock.metrics.pe_ratio, stock.metrics.beta, stock.metrics.eps = "Infinity", NAN, "3.5"
        self.assertEqual(sorted(clean(stock)), ["metrics.beta", "metrics.pe_ratio"])
        self.assertEqual((stock.metrics.pe_ratio, stock.metrics.beta, stock.metrics.eps), (None, None, 3.5))

    def test_an_item_without_its_required_value_is_left_out(self):
        report = WeeklyReport("2026-12-06 07:30:00", 49, 2026, "2026-12-04")
        good = OverviewRow("A", 10.0, "SEK", 0.01, 0.1, ["2026-12-03", "2026-12-04"], [9.0, 10.0])
        report.overview = [good, OverviewRow("B", NAN, "SEK", 0.01, 0.1)]
        clean(report)
        self.assertEqual(report.overview, [good])

    def test_every_field_can_be_garbage(self):
        """Put odd values in each field of the demo-like report in turn: it still renders, as valid JSON."""
        def paths(item, trail=()):
            for spec in fields(item):
                value = getattr(item, spec.name)
                yield (*trail, spec.name)
                first = value[0] if isinstance(value, list) and value else value
                if is_dataclass(first):
                    step = (spec.name, 0) if isinstance(value, list) else (spec.name,)
                    yield from paths(first, (*trail, *step))

        with tempfile.TemporaryDirectory() as tmp, offline_report(tmp):
            stored = builder.collect_report(["SWEC-B.ST", "VOLV-B.ST"], include_outlook=True).to_json()
        fixed = {"generated", "week", "week_year", "prices_as_of"}  # set by the program, not by a source
        odd = (NAN, "x", ["x"], None)
        for number, trail in enumerate(p for p in paths(WeeklyReport.from_json(stored)) if p[0] not in fixed):
            value = odd[number % len(odd)]
            with self.subTest(field=trail, value=value):
                report = WeeklyReport.from_json(stored)
                item = report
                for step in trail[:-1]:
                    item = item[step] if isinstance(step, int) else getattr(item, step)
                setattr(item, trail[-1], value)
                clean(report)
                json.dumps(json.loads(report.to_json()), allow_nan=False)
                render_web_edition(report)

    def test_an_old_week_that_cannot_be_drawn_does_not_stop_the_site(self):
        from weekly_close.web import site

        def render(report, **_):
            if report.week == broken:
                raise ValueError("odd")
            return "page"

        with tempfile.TemporaryDirectory() as tmp, patch.object(site, "render_web_edition", side_effect=render):
            for week in (48, 49):
                folder = Path(tmp) / f"2026-{week}"
                folder.mkdir()
                WeeklyReport("2026-12-06 07:30:00", week, 2026, "2026-12-04").save(folder / "report.json")
            broken = 48
            self.assertEqual(len(build_site(Path(tmp))), 2)
            broken = 49
            with self.assertRaises(ValueError):
                build_site(Path(tmp))


class WorldMoveTests(unittest.TestCase):
    def test_a_market_without_a_price_is_left_out(self):
        report = WeeklyReport("2026-12-06 07:30:00", 49, 2026, "2026-12-04")
        report.world.moves = [WorldMove("OMX", "^OMX", "percent", "", NAN, 0.1, 0.1, None, None)]
        with self.assertLogs("weekly_close.report.clean", "WARNING"):
            clean(report)
        self.assertEqual(report.world.moves, [])


if __name__ == "__main__":
    unittest.main()
