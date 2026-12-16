import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from weekly_close.push import alert_lines, build_message, main, send
from weekly_close.report.model import (
    InsiderBuying,
    Metrics,
    Performance,
    StockSnapshot,
    WeeklyReport,
    WorldMarkets,
    WorldMove,
)


def _report(stocks=(), moves=()) -> WeeklyReport:
    return WeeklyReport(
        generated="2026-12-06 07:30:00", week=49, week_year=2026, prices_as_of="2026-12-04",
        stocks=list(stocks), world=WorldMarkets(moves=list(moves)),
    )


def _stock(ticker, week, volatility=0.26) -> StockSnapshot:
    return StockSnapshot(ticker=ticker, last_close=100.0, performance=Performance(one_week=week),
                         metrics=Metrics(volatility=volatility))


# Usual weekly move for 26% yearly volatility: about 3.6%.
QUIET = _stock("CALM.ST", 0.02)
BIG_DROP = _stock("BRAV.ST", -0.09)
BIG_RISE = _stock("SWEC-B.ST", 0.08)


class TestAlerts(unittest.TestCase):
    def test_quiet_week_sends_nothing(self):
        self.assertEqual(alert_lines(_report([QUIET])), [])
        self.assertIsNone(build_message(_report([QUIET])))

    def test_big_moves_first_then_clusters_then_markets(self):
        cluster = _stock("INVE-B.ST", 0.0)
        cluster.insider_buying = InsiderBuying(people=3, cluster=True)
        gold = WorldMove(name="Gold", symbol="GC=F", change_kind="percent", unit="USD", last=2400.0,
                         day=0.01, week=0.06, day_ratio=1.0, week_ratio=3.4)
        lines = alert_lines(_report([QUIET, BIG_RISE, BIG_DROP, cluster], [gold]))
        self.assertEqual(lines, [
            "BRAV.ST -9.0% this week, 2.5x its usual move",
            "SWEC-B.ST +8.0% this week, 2.2x its usual move",
            "INVE-B.ST: 3 insiders bought shares",
            "Gold: large 1-week move (3.4x typical)",
        ])

    def test_long_lists_are_cut(self):
        stocks = [_stock(f"S{i}.ST", -0.10 - i / 100) for i in range(9)]
        lines = alert_lines(_report(stocks))
        self.assertEqual(len(lines), 6)
        self.assertEqual(lines[-1], "and 4 more in the report")

    def test_message_headers(self):
        headers, body = build_message(_report([BIG_DROP]), "https://example.com/latest/")
        self.assertEqual(headers["Title"], "The Weekly Close: week 49")
        self.assertEqual(headers["Click"], "https://example.com/latest/")
        self.assertIn("BRAV.ST", body)


class TestSend(unittest.TestCase):
    def test_posts_to_the_topic(self):
        calls = []
        sent = send(_report([BIG_DROP]), "secret-topic", "https://ntfy.example/",
                    post=lambda url, body, headers: calls.append((url, body, headers)) or 200)
        self.assertTrue(sent)
        url, body, headers = calls[0]
        self.assertEqual(url, "https://ntfy.example/secret-topic")
        self.assertIn("BRAV.ST -9.0%", body.decode("utf-8"))
        self.assertNotIn("Click", headers)

    def test_quiet_week_posts_nothing(self):
        calls = []
        self.assertFalse(send(_report([QUIET]), "t", post=lambda *a: calls.append(a)))
        self.assertEqual(calls, [])


class TestMain(unittest.TestCase):
    def test_dry_run_prints_and_missing_topic_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _report([BIG_DROP]).save(Path(tmp) / "weekly_close_x.json")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main([str(path), "--dry-run"], env={}), 0)
            self.assertIn("Title: The Weekly Close: week 49", out.getvalue())
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(path)], env={}), 1)
            self.assertIn("WEEKLY_CLOSE_NTFY_TOPIC", err.getvalue())


if __name__ == "__main__":
    unittest.main()
