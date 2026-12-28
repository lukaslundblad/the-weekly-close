import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from weekly_close.history import WeekRecord, load_weeks, record_for, save_week, StockRecord
from weekly_close.report.builder import collect_tips_result
from weekly_close.report.model import (
    InsiderBuying, Metrics, Performance, ShortInterest, StockSnapshot, Tip, TipResult, TipsResult, WeeklyReport,
)
from weekly_close.report.render import render_email_html, render_email_text, render_html, render_markdown, render_tips, render_web_edition
from weekly_close.report.tips import RULE_VERSION, apply_tips, change_since, choose, make_tips, near_high, reasons_text, result_line, score_tips
from weekly_close.web.site import add_edition, build_site
from weekly_close.web.tips import tips_page


def _stock(ticker: str, strength: float) -> StockSnapshot:
    """A stock that is better on everything the higher ``strength`` (0 to 1) is."""
    return StockSnapshot(
        ticker=ticker, name=f"{ticker} AB", last_close=50 + 50 * strength, currency="SEK",
        metrics=Metrics(
            pe_ratio=30 - 20 * strength, operating_margin=strength / 4, momentum_12_1=strength - 0.5, volatility=0.6 - strength / 2,
            max_drawdown=strength / 2 - 0.6, fifty_two_week_high=100.0, dividend_yield=strength / 20,
        ),
        performance=Performance(six_months=strength - 0.5),
        short_interest=ShortInterest(percent=0.05 * (1 - strength), as_of="2026-12-04"),
    )


def _stocks(count: int) -> list[StockSnapshot]:
    return [_stock(f"S{index}", index / (count - 1)) for index in range(count)]


def _report(week: int = 50, stocks: int = 10) -> WeeklyReport:
    report = WeeklyReport(generated="2026-12-13 07:30:00", week=week, week_year=2026, prices_as_of="2026-12-11", stocks=_stocks(stocks))
    apply_tips(report)
    return report


def _result(week: int = 49, rule: int = RULE_VERSION, buy: float = 0.02, sell: float = -0.01) -> TipsResult:
    return TipsResult(
        week=week, week_year=2026, rule=rule, since="2026-12-04", until="2026-12-11", list_change=0.01, index_change=0.005,
        tips=[TipResult("S9", "buy", "S9 AB", buy, buy > 0.01), TipResult("S0", "sell", "S0 AB", sell, sell < 0.01)],
    )


def _history(closes: list[float], start: str = "2026-12-04") -> pd.DataFrame:
    return pd.DataFrame({"Close": closes}, index=pd.bdate_range(start, periods=len(closes)))


class RuleTests(unittest.TestCase):
    def test_the_best_get_a_buy_and_the_worst_a_sell(self):
        tips = make_tips(_stocks(10))
        self.assertEqual([(t.call, t.ticker) for t in tips], [("buy", "S9"), ("buy", "S8"), ("sell", "S0"), ("sell", "S1")])
        self.assertEqual(tips[0].price, 100.0)

    def test_the_number_follows_the_list(self):
        points = {f"S{index:02d}": index / 30 for index in range(30)}
        self.assertEqual([len(side) for side in choose(points)], [3, 3])
        self.assertEqual(choose(dict(list(points.items())[:4])), (["S03"], ["S00"]))
        self.assertEqual(choose(dict(list(points.items())[:3])), ([], []))

    def test_a_short_list_gets_none(self):
        report = _report(stocks=3)
        self.assertEqual((report.tips, report.tips_rule), ([], 0))

    def test_a_stock_with_too_few_numbers_or_no_prices_gets_no_tip(self):
        bare = StockSnapshot(ticker="BARE", last_close=10.0, metrics=Metrics(dividend_yield=0.2))
        broken = StockSnapshot(ticker="BROKEN", error="no_prices")
        self.assertFalse({"BARE", "BROKEN"} & {t.ticker for t in make_tips([*_stocks(6), bare, broken])})

    def test_near_high_needs_both_prices_and_stops_at_one(self):
        self.assertEqual(near_high(StockSnapshot("A", last_close=101.0, metrics=Metrics(fifty_two_week_high=100.0))), 1.0)
        self.assertIsNone(near_high(StockSnapshot("A", last_close=101.0)))

    def test_reasons_say_why_with_numbers(self):
        stocks = _stocks(10)
        stocks[9].insider_buying = InsiderBuying(people=2)
        for tip in make_tips(stocks):
            self.assertEqual(len(tip.reasons), 2)
        text = reasons_text(make_tips(stocks)[0])
        self.assertTrue(text[0].isupper() and text.endswith("."))
        self.assertIn("right at it", " ".join(reasons_text(t) for t in [Tip("A", "buy", reasons=["near its 52-week high (right at it)"])]))
        self.assertNotIn("nan", " ".join(reasons_text(t) for t in make_tips(stocks)).lower())


class ScoreTests(unittest.TestCase):
    def test_counts_from_the_first_close_after_the_tip(self):
        # Friday 100, Monday 110, then up to 121: the jump over the weekend can't be had.
        self.assertAlmostEqual(change_since(_history([100, 110, 115, 121]), "2026-12-04"), 0.10)
        self.assertIsNone(change_since(_history([100, 110]), "2026-12-04"))
        self.assertIsNone(change_since(None, "2026-12-04"))

    def test_a_tip_is_right_against_the_list_not_against_zero(self):
        before = WeekRecord(49, 2026, "2026-12-04", {t: StockRecord() for t in "ABCD"}, [Tip("A", "buy"), Tip("D", "sell")], 1)
        result = score_tips(before, {"A": -0.01, "B": -0.03, "C": -0.03, "D": -0.05}, "2026-12-11")
        self.assertAlmostEqual(result.list_change, -0.03)
        self.assertEqual([tip.right for tip in result.tips], [True, True])
        self.assertIn("2 of 2 tips from week 49 were right", result_line(result))

    def test_a_tip_without_prices_is_neither_right_nor_wrong(self):
        before = WeekRecord(49, 2026, "2026-12-04", {t: StockRecord() for t in "ABCDE"}, [Tip("A", "buy"), Tip("E", "sell")], 1)
        result = score_tips(before, {"B": 0.0, "C": 0.0, "D": 0.0, "E": 0.01}, "2026-12-11")
        self.assertEqual([tip.right for tip in result.tips], [None, False])
        self.assertIn("0 of 1 tips", result_line(result))

    def test_the_stored_week_is_scored_even_for_a_stock_taken_off_the_list(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"WEEKLY_CLOSE_STATE_PATH": f"{folder}/seen.json"}):
            report = _report(week=49)
            report.prices_as_of = "2026-12-04"
            save_week(record_for(report))
            self.assertEqual([t.ticker for t in load_weeks()[0].tips], [t.ticker for t in report.tips])
            with patch("weekly_close.report.builder.fetch_stock_data", return_value=_history([100, 110, 121])), patch(
                "weekly_close.report.builder.fetch_index_data", return_value=_history([100, 100, 101])
            ):
                result = collect_tips_result("2026-50", "2026-12-11")
                self.assertIsNone(collect_tips_result("2026-49", "2026-12-04"))
        self.assertEqual((result.week, result.rule), (49, RULE_VERSION))
        self.assertAlmostEqual(result.index_change, 0.01)
        self.assertEqual(result.tips[0].name, "S9 AB")

    def test_weeks_stored_before_the_tips_still_load(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "2026-48.json"
            path.write_text(json.dumps({"version": 2, "week": 48, "week_year": 2026, "stocks": {}, "tips": "?"}), encoding="utf-8")
            self.assertEqual(load_weeks(Path(folder))[0].tips, [])


class PageTests(unittest.TestCase):
    def test_adds_up_the_weeks_of_the_current_rule(self):
        reports = []
        for week, result in ((48, None), (49, _result(48, rule=RULE_VERSION + 1)), (50, _result(49)), (51, _result(50, buy=0.0))):
            report = _report(week)
            report.tips_result = result
            reports.append((f"2026-{week}", report))
        page = tips_page(reports)
        self.assertEqual((page.slug, [slug for slug, _ in page.history]), ("2026-51", ["2026-51", "2026-50"]))
        score = page.score
        self.assertEqual((score.weeks, score.buy_right, score.buy_total, score.sell_right), (2, 1, 2, 2))
        self.assertAlmostEqual(score.buy, 0.01)
        html = render_tips(page)
        self.assertIn("1 of 2", html)
        self.assertIn("../2026-51/index.html#stock-s9", html)

    def test_the_page_works_before_there_is_anything_to_show(self):
        self.assertIn("The first tips come with the first edition", render_tips(tips_page([])))
        html = render_tips(tips_page([("2026-50", _report(stocks=3))]))
        self.assertIn("at least 4 stocks", html)
        self.assertIn("Nothing to score yet", html)
        self.assertNotIn("Score so far", html)

    def test_the_public_demo_has_no_trace_of_the_tips(self):
        report = _report()
        report.tips_result = _result()
        with tempfile.TemporaryDirectory() as folder:
            source, site = Path(folder) / "report.json", Path(folder) / "site"
            report.save(source)
            for hide in ("", "1"):
                with patch.dict("os.environ", {"WEEKLY_CLOSE_HIDE_TIPS": hide}):
                    week = add_edition(source, site)
                    build_site(site)
                with self.subTest(hide=hide):
                    self.assertEqual((site / "tips").exists(), not hide)
                    self.assertEqual(bool(WeeklyReport.load(week / "report.json").tips), not hide)
                    for page in (week, site, site / "dashboard"):
                        self.assertEqual("tips/index.html" in (page / "index.html").read_text(encoding="utf-8"), not hide)

    def test_every_format_has_the_tips_and_last_weeks_result(self):
        report = _report()
        report.tips_result = _result()
        for render in (render_markdown, render_html, render_web_edition, render_email_html, render_email_text):
            text = render(WeeklyReport.from_json(report.to_json()))
            with self.subTest(render.__name__):
                self.assertIn("tips for the coming week", text.lower())
                self.assertIn("2 of 2 tips from week 49 were right", text)
                self.assertIn("about as often as a coin", text)
        self.assertNotIn("tips for the coming week", render_markdown(_report(stocks=3)).lower())


if __name__ == "__main__":
    unittest.main()
