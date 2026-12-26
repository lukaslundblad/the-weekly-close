import unittest

from weekly_close.report.model import (
    InsiderBuying,
    InsiderPurchase,
    Metrics,
    Performance,
    PressRelease,
    Score,
    ShortInterest,
    StockSnapshot,
)
from weekly_close.report.render import score_text
from weekly_close.report.scorecard import (
    apply_scorecards,
    band,
    percentile_ranks,
    scorecards,
    stock_signals,
)


def _stock(ticker, **metrics) -> StockSnapshot:
    six_months = metrics.pop("six_months", None)
    one_week = metrics.pop("one_week", None)
    return StockSnapshot(
        ticker=ticker, currency="SEK", last_close=100.0,
        performance=Performance(one_week=one_week, six_months=six_months), metrics=Metrics(**metrics),
    )


def _scores(card) -> dict[str, int | None]:
    return {score.name: score.value for score in card}


class TestRanking(unittest.TestCase):
    def test_percentile_ranks_with_ties(self):
        self.assertEqual(percentile_ranks({"a": 1.0, "b": 3.0, "c": 2.0}), {"a": 0.0, "b": 1.0, "c": 0.5})
        self.assertEqual(percentile_ranks({"a": 1.0, "b": 1.0, "c": 2.0}), {"a": 0.25, "b": 0.25, "c": 1.0})
        self.assertEqual(percentile_ranks({"a": 1.0}), {})

    def test_bands(self):
        self.assertEqual([band(r) for r in (0.0, 0.19, 0.2, 0.5, 0.99, 1.0)], [1, 1, 2, 3, 5, 5])


class TestScorecards(unittest.TestCase):
    def test_cheap_profitable_rising_stock_scores_high(self):
        stocks = [
            _stock("CHEAP.ST", ev_to_ebit=6.0, pe_ratio=8.0, roic=0.25, momentum_12_1=0.4, six_months=0.2,
                   volatility=0.15, max_drawdown=-0.05),
            _stock("MID.ST", ev_to_ebit=12.0, pe_ratio=15.0, roic=0.12, momentum_12_1=0.0, six_months=0.0,
                   volatility=0.25, max_drawdown=-0.12),
            _stock("DEAR.ST", ev_to_ebit=30.0, pe_ratio=40.0, roic=0.02, momentum_12_1=-0.3, six_months=-0.2,
                   volatility=0.45, max_drawdown=-0.35),
        ]
        cards = scorecards(stocks)

        self.assertEqual(_scores(cards["CHEAP.ST"]),
                         {"Value": 5, "Quality": 5, "Momentum": 5, "Sentiment": None, "Risk": 1})
        self.assertEqual(_scores(cards["MID.ST"])["Value"], 3)
        self.assertEqual(_scores(cards["DEAR.ST"]),
                         {"Value": 1, "Quality": 1, "Momentum": 1, "Sentiment": None, "Risk": 5})

    def test_losses_are_not_ranked_as_cheap(self):
        stocks = [_stock("A", pe_ratio=-4.0), _stock("B", pe_ratio=10.0), _stock("C", pe_ratio=20.0),
                  _stock("D", pe_ratio=30.0)]
        cards = scorecards(stocks)
        self.assertIsNone(_scores(cards["A"])["Value"])
        self.assertEqual(_scores(cards["B"])["Value"], 5)

    def test_investment_companies_are_not_ranked_on_value(self):
        stocks = [_stock("INVE-B.ST", pe_ratio=6.0), *(_stock(t, pe_ratio=pe) for t, pe in (("B", 10.0), ("C", 20.0), ("D", 30.0)))]
        cards = scorecards(stocks)
        self.assertIsNone(_scores(cards["INVE-B.ST"])["Value"])
        self.assertEqual(_scores(cards["B"])["Value"], 5)

    def test_sentiment_uses_insiders_and_shorts(self):
        stocks = [_stock(t) for t in ("A", "B", "C")]
        stocks[0].insider_buying = InsiderBuying(people=2, cluster=True)
        stocks[0].short_interest = ShortInterest(percent=None, as_of=None, change=-0.002)
        stocks[1].short_interest = ShortInterest(percent=0.01, as_of=None, change=0.0)
        stocks[2].short_interest = ShortInterest(percent=0.05, as_of=None, change=0.01)
        cards = scorecards(stocks)
        self.assertEqual([_scores(cards[t])["Sentiment"] for t in "ABC"], [5, 3, 1])

    def test_an_unavailable_insider_register_does_not_count_as_no_buying(self):
        stocks = [_stock(t) for t in ("A", "B", "C")]
        for stock, percent in zip(stocks, (0.0, 0.01, 0.05), strict=True):
            stock.short_interest = ShortInterest(percent=percent, as_of=None)
        cards = scorecards(stocks, insiders_known=False)
        self.assertEqual([_scores(cards[t])["Sentiment"] for t in "ABC"], [5, 3, 1])

    def test_too_few_stocks_leave_the_card_out(self):
        stocks = [_stock("A", pe_ratio=10.0), _stock("B", pe_ratio=20.0), StockSnapshot("C", error="no_prices")]
        apply_scorecards(stocks)
        self.assertEqual([s.scorecard for s in stocks], [[], [], []])


class TestScoreText(unittest.TestCase):
    def test_wording(self):
        self.assertEqual(score_text(Score("Value", 4, 3)), "4/5 (up from 3)")
        self.assertEqual(score_text(Score("Value", 2, 3)), "2/5 (down from 3)")
        self.assertEqual(score_text(Score("Value", 2, 2)), "2/5")
        self.assertEqual(score_text(Score("Value", None, 2)), "N/A")


class TestSignals(unittest.TestCase):
    def test_quiet_week_has_none(self):
        stock = _stock("A", one_week=0.01, volatility=0.3, fifty_two_week_low=80.0, fifty_two_week_high=120.0)
        self.assertEqual(stock_signals(stock, "2026-12-04"), [])

    def test_no_prices_no_signals(self):
        self.assertEqual(stock_signals(StockSnapshot("A", error="no_prices"), "2026-12-04"), [])

    def test_insider_short_move_and_extremes(self):
        stock = _stock("A", one_week=-0.09, volatility=0.25, fifty_two_week_low=99.8, fifty_two_week_high=150.0)
        stock.insider_buying = InsiderBuying(
            purchases=[InsiderPurchase(day="2026-12-02", person="Åsa Bergman", role="CEO", shares=5000,
                                       price=400.0, currency="SEK", value=2_000_000)],
            people=2, cluster=True,
        )
        stock.short_interest = ShortInterest(percent=0.028, as_of="2026-12-03", change=0.016)
        self.assertEqual(stock_signals(stock, "2026-12-04"), [
            "Insider purchase: CEO Åsa Bergman bought 2.0M SEK of shares on 2 Dec.",
            "Cluster buy: 2 insiders bought in the last 30 days.",
            "Short interest rose from 1.2% to 2.8%.",
            "Fell 9.0% this week, 2.6 times its usual weekly move.",
            "At a 52-week low.",
        ])

    def test_purchases_from_earlier_weeks_are_not_signals(self):
        stock = _stock("A")
        purchase = InsiderPurchase("2026-11-18", "Åsa Bergman", "CEO", 5000, 400.0, "SEK", 2_000_000)
        stock.insider_buying = InsiderBuying(purchases=[purchase], people=2, cluster=True, is_new=False)
        self.assertEqual(stock_signals(stock, "2026-12-04"), [])

    def test_short_interest_dropping_below_reporting(self):
        stock = _stock("A")
        stock.short_interest = ShortInterest(percent=None, as_of=None, change=-0.006)
        self.assertEqual(stock_signals(stock, "2026-12-04"), ["Short interest fell from 0.6% to 0.0%."])

    def test_financial_report_this_week_only(self):
        stock = _stock("A")
        stock.press_releases = [
            PressRelease(day="2026-12-01", title="Press note", link=None),
            PressRelease(day="2026-11-20", title="Old interim report", link=None, financial_report=True),
        ]
        self.assertEqual(stock_signals(stock, "2026-12-04"), [])
        stock.press_releases.append(PressRelease(day="2026-12-03", title="Q3 report", link=None,
                                                 financial_report=True))
        self.assertEqual(stock_signals(stock, "2026-12-04"), ["Financial report published on 3 Dec: Q3 report."])
        self.assertEqual(stock_signals(stock, "2026-12-10"), [])  # a week later: the last edition had it


if __name__ == "__main__":
    unittest.main()
