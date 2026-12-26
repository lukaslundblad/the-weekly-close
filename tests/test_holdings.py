import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from weekly_close.holdings import Holding, holdings_path, main, parse_holdings, portfolio, render_page
from weekly_close.report.model import Dividends, DividendYear, OverviewRow, Performance, StockSnapshot, WeeklyReport


def _report() -> WeeklyReport:
    return WeeklyReport(
        generated="2026-12-06 07:30:00", week=49, week_year=2026, prices_as_of="2026-12-04",
        overview=[
            OverviewRow("BRAV.ST", last=100.0, currency="SEK", one_week=0.25, six_months=0.1),
            OverviewRow("NOVO-B.CO", last=500.0, currency="DKK", one_week=-0.05, six_months=None),
        ],
        stocks=[StockSnapshot("SWEC-B.ST", currency="SEK", last_close=150.0, performance=Performance(one_week=0.0))],
    )


class TestParse(unittest.TestCase):
    def test_lines_comments_and_problems(self):
        text = "# ticker shares price\nbrav.st 120 84,50\nSWEC-B.ST 40 151.2  # bought 2025\n\nBAD 1\nX.ST -1 5\n"
        holdings, problems = parse_holdings(text)
        self.assertEqual(holdings, [Holding("BRAV.ST", 120.0, 84.5), Holding("SWEC-B.ST", 40.0, 151.2)])
        self.assertEqual(len(problems), 2)
        self.assertIn("line 5", problems[0])

    def test_path_setting(self):
        self.assertEqual(holdings_path({}), Path("holdings.txt"))
        self.assertEqual(holdings_path({"WEEKLY_CLOSE_HOLDINGS_PATH": "/x/h.txt"}), Path("/x/h.txt"))


class TestPortfolio(unittest.TestCase):
    def test_values_gains_and_totals_per_currency(self):
        book = portfolio(
            [Holding("BRAV.ST", 10, 80.0), Holding("SWEC-B.ST", 2, 200.0), Holding("NOVO-B.CO", 1, 400.0),
             Holding("GONE.ST", 5, 10.0)],
            _report(),
        )
        brav = next(p for p in book.positions if p.ticker == "BRAV.ST")
        self.assertEqual((brav.value, brav.gain), (1000.0, 200.0))
        self.assertAlmostEqual(brav.gain_fraction, 0.25)
        self.assertAlmostEqual(brav.week_change_value, 200.0)  # 800 -> 1000
        sek = next(t for t in book.totals if t.currency == "SEK")
        self.assertEqual((sek.cost, sek.value), (1200.0, 1300.0))
        self.assertAlmostEqual(sek.week_change, 200.0)
        self.assertEqual([t.currency for t in book.totals], ["SEK", "DKK"])
        self.assertEqual(book.unpriced, ["GONE.ST"])


class TestDividends(unittest.TestCase):
    def test_a_year_of_dividends(self):
        report = _report()
        report.stocks = [
            StockSnapshot("BRAV.ST", name="Bravida", currency="SEK", dividends=Dividends(
                years=[DividendYear(2025, 3.75), DividendYear(2026, 3.8, extra=2.0)], months=[4], last_day="2026-04-25")),
            StockSnapshot("NOVO-B.CO", name="Novo Nordisk", currency="DKK", dividends=Dividends()),
        ]
        book = portfolio([Holding("BRAV.ST", 10, 76.0), Holding("NOVO-B.CO", 1, 400.0), Holding("X.ST", 1, 1.0)], report)
        self.assertEqual({p.ticker: p.dividends for p in book.positions}, {"BRAV.ST": 38.0, "NOVO-B.CO": 0.0, "X.ST": None})
        self.assertEqual([t.dividends for t in book.totals], [38.0, 0.0])
        page = render_page(report, book)
        self.assertIn("Dividends: about 38.00 SEK a year.", page)
        self.assertIn('<td>Bravida</td><td class="extra" align="right">3.80 SEK</td><td align="right">38.00 SEK</td><td align="right">5.00%</td>'
                      "<td>usually Apr</td>", page)
        self.assertEqual(page.count("Novo Nordisk"), 1)

    def test_no_section_without_any(self):
        self.assertNotIn("<h2>Dividends</h2>", render_page(_report(), portfolio([Holding("BRAV.ST", 10, 80.0)], _report())))


class TestCommand(unittest.TestCase):
    def test_writes_a_private_page_next_to_the_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = _report().save(Path(tmp) / "weekly_close_x.json")
            holdings = Path(tmp) / "holdings.txt"
            holdings.write_text("BRAV.ST 10 80\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main([str(data), "--holdings", str(holdings)], env={}), 0)
            page = (Path(tmp) / "holdings.html").read_text(encoding="utf-8")
        self.assertIn("Your holdings", page)
        self.assertIn('<span class="up">+200.00 SEK</span>', page)
        self.assertIn("1,000.00 SEK", page)
        self.assertIn('content="noindex, nofollow"', page)

    def test_missing_file(self):
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["--holdings", "/nonexistent/h.txt"], env={}), 1)
        self.assertIn("No holdings file", err.getvalue())


if __name__ == "__main__":
    unittest.main()
