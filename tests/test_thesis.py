import unittest

from weekly_close.report.model import Metrics, Performance, ShortInterest, StockSnapshot
from weekly_close.thesis import Condition, check, parse_annotation, parse_watch


def _stock(**metrics) -> StockSnapshot:
    return StockSnapshot(
        ticker="BRAV.ST", currency="SEK", last_close=95.5,
        performance=Performance(one_week=-0.03, six_months=0.1), metrics=Metrics(**metrics),
    )


class TestParsing(unittest.TestCase):
    def test_annotation(self):
        self.assertEqual(parse_annotation(" thesis: margin recovery; watch: margin > 6% "),
                         ("margin recovery", "margin > 6%"))
        self.assertEqual(parse_annotation("watch: pe < 15"), (None, "pe < 15"))
        self.assertEqual(parse_annotation("note: x; thesis:"), (None, None))
        self.assertEqual(parse_annotation(""), (None, None))

    def test_rules_with_aliases_percent_and_and(self):
        self.assertEqual(parse_watch("operating_margin > 6%"), [Condition("operating_margin", ">", 0.06)])
        self.assertEqual(parse_watch("P/E <= 15 and momentum >= -5%"),
                         [Condition("pe_ratio", "<=", 15.0), Condition("momentum_12_1", ">=", -0.05)])
        self.assertEqual(parse_watch("price>100"), [Condition("last_close", ">", 100.0)])

    def test_unreadable_rules(self):
        for rule in ("", "margin is high", "unknown_metric > 3", "pe > 10 and", "pe = 10"):
            self.assertIsNone(parse_watch(rule), rule)


class TestCheck(unittest.TestCase):
    def test_no_thesis_no_rule(self):
        self.assertIsNone(check(_stock(), None, None))

    def test_thesis_without_rule_is_shown_unchecked(self):
        result = check(_stock(), "a good business", None)
        self.assertEqual((result.text, result.checks, result.holds), ("a good business", [], None))

    def test_holds(self):
        result = check(_stock(operating_margin=0.071, pe_ratio=14.0), None, "margin > 6% and pe < 15")
        self.assertTrue(result.holds)
        self.assertEqual([c.text for c in result.checks],
                         ["operating margin 7.1% (rule: > 6.0%)", "P/E 14 (rule: < 15)"])

    def test_one_broken_condition_breaks_the_rule(self):
        result = check(_stock(operating_margin=0.05, pe_ratio=14.0), None, "margin > 6% and pe < 15")
        self.assertIs(result.holds, False)
        self.assertEqual([c.holds for c in result.checks], [False, True])

    def test_missing_number_is_not_checked(self):
        result = check(_stock(pe_ratio=14.0), None, "pe < 15 and roic > 10%")
        self.assertIsNone(result.holds)
        self.assertEqual(result.checks[1].text, "ROIC is not available (rule: > 10.0%)")
        broken = check(_stock(pe_ratio=20.0), None, "pe < 15 and roic > 10%")
        self.assertIs(broken.holds, False)

    def test_price_performance_and_short_interest(self):
        stock = _stock()
        stock.short_interest = ShortInterest(percent=None, as_of=None)
        result = check(stock, None, "price > 90 and week > -5% and short < 1%")
        self.assertTrue(result.holds)
        self.assertEqual(result.checks[0].text, "last close 95.5 (rule: > 90)")

    def test_unreadable_rule_gives_a_note(self):
        result = check(_stock(), "x", "margin is high")
        self.assertIn('Could not read the rule "margin is high"', result.note)
        self.assertIsNone(result.holds)

    def test_stock_without_prices(self):
        result = check(StockSnapshot(ticker="X", error="no_prices"), None, "pe < 10")
        self.assertIsNone(result.holds)


if __name__ == "__main__":
    unittest.main()
