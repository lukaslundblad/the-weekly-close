import json
import tempfile
import unittest
from pathlib import Path

from weekly_close.report.model import Metrics, Performance, ShortInterest, StockSnapshot, WeeklyReport
from weekly_close.web.dashboard import MEASURES, dashboard_data
from weekly_close.web.site import build_site


def _report(week, stocks) -> WeeklyReport:
    return WeeklyReport(generated=f"2026-12-0{week - 44} 07:30:00", week=week, week_year=2026,
                        prices_as_of="2026-12-04", stocks=stocks)


def _stock(ticker, close, pe=None, short=None):
    stock = StockSnapshot(ticker, currency="SEK", last_close=close, performance=Performance(one_week=0.01),
                          metrics=Metrics(pe_ratio=pe))
    if short is not None:
        stock.short_interest = ShortInterest(percent=short or None, as_of=None)
    return stock


class TestData(unittest.TestCase):
    def test_weeks_oldest_first_with_gaps_as_none(self):
        data = dashboard_data([
            ("2026-49", _report(49, [_stock("A.ST", 110.0, pe=12.0), _stock("B.ST", 50.0, short=0)])),
            ("2026-48", _report(48, [_stock("A.ST", 100.0), StockSnapshot("B.ST", error="no_prices")])),
        ])
        self.assertEqual(data["weeks"], ["2026-48", "2026-49"])
        self.assertEqual(list(data["stocks"]), ["A.ST", "B.ST"])
        a = data["stocks"]["A.ST"]["values"]
        self.assertEqual(a["last_close"], [100.0, 110.0])
        self.assertEqual(a["pe_ratio"], [None, 12.0])
        b = data["stocks"]["B.ST"]["values"]
        self.assertEqual(b["last_close"], [None, 50.0])
        self.assertEqual(b["short_interest"], [None, 0.0])  # below the reporting level counts as zero
        self.assertEqual([m["key"] for m in data["measures"]], [key for key, _, _ in MEASURES])

    def test_empty(self):
        self.assertEqual(dashboard_data([])["stocks"], {})


class TestPage(unittest.TestCase):
    def test_build_writes_the_dashboard_and_links_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            for week, close in ((48, 100.0), (49, 110.0)):
                folder = site / f"2026-{week}"
                folder.mkdir()
                _report(week, [_stock("A.ST", close)]).save(folder / "report.json")
            build_site(site)
            page = (site / "dashboard" / "index.html").read_text(encoding="utf-8")
            archive = (site / "index.html").read_text(encoding="utf-8")
        data = json.loads(page.split('<script type="application/json" id="dash-data">')[1].split("</script>")[0])
        self.assertEqual(data["stocks"]["A.ST"]["values"]["last_close"], [100.0, 110.0])
        self.assertEqual(data["stocks"]["A.ST"]["name"], "A.ST")
        self.assertIn("2 stored weeks, week 48 to week 49, 2026", page)
        self.assertIn('href="dashboard/index.html"', archive)

    def test_empty_site_has_an_empty_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_site(Path(tmp))
            page = (Path(tmp) / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertIn("No weeks stored yet.", page)


if __name__ == "__main__":
    unittest.main()
