import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from weekly_close.history import (
    StockRecord,
    WeekRecord,
    apply_history,
    history_dir,
    load_weeks,
    previous_week,
    record_for,
    save_week,
    what_changed,
)
from weekly_close.report.model import (
    InsiderBuying,
    Metrics,
    Performance,
    ShortInterest,
    StockSnapshot,
    WeeklyReport,
)


def _report(week=49, stocks=None) -> WeeklyReport:
    return WeeklyReport(
        generated="2026-12-06 07:30:00", week=week, week_year=2026, prices_as_of="2026-12-04",
        stocks=stocks if stocks is not None else [],
    )


def _stock(ticker="SWEC-B.ST", **metrics) -> StockSnapshot:
    return StockSnapshot(
        ticker=ticker, currency="SEK", last_close=160.0,
        performance=Performance(one_week=0.02), metrics=Metrics(**metrics),
    )


class TestRecords(unittest.TestCase):
    def test_record_keeps_numbers_of_stocks_with_prices_only(self):
        stock = _stock(pe_ratio=20.0, roic=0.1)
        stock.short_interest = ShortInterest(percent=0.012, as_of="2026-12-03")
        stock.insider_buying = InsiderBuying(people=2, cluster=True)
        record = record_for(_report(stocks=[stock, StockSnapshot(ticker="X.ST", error="no_prices")]))

        self.assertEqual(record.slug, "2026-49")
        self.assertEqual(list(record.stocks), ["SWEC-B.ST"])
        kept = record.stocks["SWEC-B.ST"]
        self.assertEqual(kept.metrics, {"pe_ratio": 20.0, "roic": 0.1})
        self.assertEqual((kept.last_close, kept.one_week, kept.short_interest, kept.insider_buyers),
                         (160.0, 0.02, 0.012, 2))

    def test_save_and_load_round_trip_sorted_oldest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            for week in (49, 47, 48):
                save_week(WeekRecord(week=week, week_year=2026, prices_as_of="x",
                                     stocks={"A.ST": StockRecord(last_close=float(week))}), Path(tmp))
            (Path(tmp) / "notes.txt").write_text("ignored")
            (Path(tmp) / "2026-50.json").write_text("{broken")
            (Path(tmp) / "2026-51.json").write_text(json.dumps({"version": 99}))
            weeks = load_weeks(Path(tmp))

        self.assertEqual([w.slug for w in weeks], ["2026-47", "2026-48", "2026-49"])
        self.assertEqual(weeks[0].stocks["A.ST"].last_close, 47.0)

    def test_missing_directory_is_empty(self):
        self.assertEqual(load_weeks(Path("/nonexistent/history")), [])

    def test_previous_week_is_the_newest_before_the_slug(self):
        weeks = [WeekRecord(week=w, week_year=y, prices_as_of="") for y, w in ((2025, 52), (2026, 1), (2026, 3))]
        self.assertEqual(previous_week("2026-03", weeks).slug, "2026-01")
        self.assertEqual(previous_week("2026-01", weeks).slug, "2025-52")
        self.assertIsNone(previous_week("2025-52", weeks))

    def test_history_dir_follows_the_state_path(self):
        with patch.dict("os.environ", {"WEEKLY_CLOSE_STATE_PATH": "/data/state/seen.json"}):
            self.assertEqual(history_dir(), Path("/data/state/history"))


class TestWhatChanged(unittest.TestCase):
    def test_ratio_moves_of_ten_percent_or_more(self):
        before = StockRecord(metrics={"pe_ratio": 20.0, "ev_to_ebit": 10.0})
        lines = what_changed(_stock(pe_ratio=17.0, ev_to_ebit=10.5), before)
        self.assertEqual(lines, ["P/E fell from 20.0 to 17.0."])

    def test_negative_ratios_are_not_compared(self):
        before = StockRecord(metrics={"pe_ratio": -5.0})
        self.assertEqual(what_changed(_stock(pe_ratio=12.0), before), [])

    def test_margins_in_percentage_points(self):
        before = StockRecord(metrics={"operating_margin": 0.10, "roic": 0.12, "dividend_yield": 0.03})
        lines = what_changed(_stock(operating_margin=0.104, roic=0.10, dividend_yield=0.034), before)
        self.assertEqual(lines, ["ROIC fell from 12.0% to 10.0%.", "Dividend yield rose from 3.0% to 3.4%."])

    def test_momentum_sign_flip_and_new_insider_buying(self):
        stock = _stock(momentum_12_1=-0.05)
        stock.insider_buying = InsiderBuying(people=1)
        lines = what_changed(stock, StockRecord(metrics={"momentum_12_1": 0.08}))
        self.assertEqual(lines, [
            "12-1 month momentum turned negative (-5.0%).",
            "Insider buying started: 1 insider bought shares.",
        ])

    def test_continuing_insider_buying_is_not_news(self):
        stock = _stock()
        stock.insider_buying = InsiderBuying(people=2)
        self.assertEqual(what_changed(stock, StockRecord(insider_buyers=1)), [])


class TestApplyHistory(unittest.TestCase):
    def test_fills_changes_from_the_previous_week_and_stores_this_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_week(WeekRecord(week=47, week_year=2026, prices_as_of="",
                                 stocks={"SWEC-B.ST": StockRecord(metrics={"pe_ratio": 30.0})}), Path(tmp))
            report = _report(stocks=[_stock(pe_ratio=20.0), _stock("NEW.ST", pe_ratio=5.0)])
            used = apply_history(report, Path(tmp))
            stored = [w.slug for w in load_weeks(Path(tmp))]

        self.assertEqual(used.slug, "2026-47")
        self.assertEqual(report.stocks[0].changes, ["P/E fell from 30.0 to 20.0."])
        self.assertEqual(report.stocks[0].changes_since, "week 47")
        self.assertEqual((report.stocks[1].changes, report.stocks[1].changes_since), ([], None))
        self.assertEqual(stored, ["2026-47", "2026-49"])

    def test_scores_are_stored_and_compared(self):
        from weekly_close.report.model import Score

        with tempfile.TemporaryDirectory() as tmp:
            save_week(WeekRecord(week=48, week_year=2026, prices_as_of="",
                                 stocks={"SWEC-B.ST": StockRecord(scores={"Value": 2, "Risk": 4})}), Path(tmp))
            stock = _stock()
            stock.scorecard = [Score("Value", 3), Score("Quality", None), Score("Risk", 4)]
            apply_history(_report(stocks=[stock]), Path(tmp))
            stored = load_weeks(Path(tmp))[-1].stocks["SWEC-B.ST"].scores

        self.assertEqual([s.previous for s in stock.scorecard], [2, None, 4])
        self.assertEqual(stored, {"Value": 3, "Risk": 4})

    def test_numbers_counted_another_way_before_are_not_compared(self):
        item = {"metrics": {"dividend_yield": 0.038, "pe_ratio": 18.0}, "scores": {"Value": 5, "Risk": 2}}
        with tempfile.TemporaryDirectory() as tmp:
            for version, week in ((1, 47), (2, 48)):
                (Path(tmp) / f"2026-{week}.json").write_text(
                    json.dumps({"version": version, "week": week, "week_year": 2026, "stocks": {"PROT.OL": item}}))
            old, new = (week.stocks["PROT.OL"] for week in load_weeks(Path(tmp)))
        self.assertEqual((old.metrics, old.scores), ({"pe_ratio": 18.0}, {"Risk": 2}))
        self.assertEqual((new.metrics, new.scores), (item["metrics"], item["scores"]))

    def test_first_week_has_no_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = _report(stocks=[_stock(pe_ratio=20.0)])
            self.assertIsNone(apply_history(report, Path(tmp)))
        self.assertIsNone(report.stocks[0].changes_since)

    def test_never_raises(self):
        with patch("weekly_close.history.save_week", side_effect=OSError("disk full")), \
                self.assertLogs("weekly_close.history", level="WARNING"):
            self.assertIsNone(apply_history(_report(stocks=[_stock()]), Path("/tmp/unused")))


if __name__ == "__main__":
    unittest.main()
