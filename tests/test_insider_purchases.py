"""How the report and the alert describe insider purchases (``report/insiders.py``)."""
import unittest
from datetime import date

from weekly_close.fi_registers import InsiderSummary, Purchase
from weekly_close.report.insiders import PURCHASES_SHOWN, buying_text, insider_buying, top_role, total_sek

TODAY = date(2026, 12, 6)


def bought(person="Anna Ek", role="Board member", published="2026-12-03", shares=1_000, price=100.0, currency="SEK", related=False):
    return Purchase("Sweco AB", person, role, published, published, shares, price, currency, related=related)


def buying(purchases, **kwargs):
    people = len({p.person for p in purchases})
    return insider_buying(InsiderSummary(purchases, people), TODAY, **kwargs)


class TestInsiderBuying(unittest.TestCase):
    def test_no_purchases(self):
        self.assertIsNone(insider_buying(None, TODAY))
        self.assertIsNone(insider_buying(InsiderSummary([], 0), TODAY))

    def test_one_sentence_says_who_how_much_and_where_the_price_is(self):
        purchases = [bought("A", "CEO"), bought("B", "CFO", published="2026-11-20", shares=20_000), bought("C")]
        closes = {"2026-11-19": 90.0, "2026-11-20": 80.0, "2026-11-23": 85.0, "2026-12-04": 84.0}
        found = buying(purchases, price=84.0, high=120.0, closes=closes)
        self.assertEqual(
            buying_text(found),
            "3 insiders, including the CFO, bought shares for 2.2M SEK in the last 30 days. The price is 30% below "
            "its 52-week high and has risen 5.0% since the first of these purchases was published.",
        )
        self.assertTrue(found.new_cluster)

    def test_missing_prices_leave_their_part_out(self):
        self.assertEqual(buying_text(buying([bought(price=None)])), "1 insider bought shares in the last 30 days.")
        self.assertEqual(buying_text(buying([bought(role="Chair")], price=99.0, high=100.0)),
                         "The chair bought shares for 100.0K SEK in the last 30 days.")

    def test_older_purchases_are_not_this_weeks_news(self):
        self.assertTrue(buying([bought(published="2026-11-30")]).is_new)
        self.assertFalse(buying([bought(published="2026-11-29")]).is_new)

    def test_a_long_list_is_cut_but_counted(self):
        found = buying([bought(f"Person {n}") for n in range(8)])
        self.assertEqual((len(found.purchases), found.count, found.people), (PURCHASES_SHOWN, 8, 8))

    def test_amounts_and_roles(self):
        self.assertAlmostEqual(total_sek([bought(), bought(currency="EUR"), bought(currency="XYZ")]), 1_200_000)
        self.assertIsNone(total_sek([bought(price=None)]))
        self.assertEqual(top_role([bought(role="CFO", related=True), bought(role="CEO")]), "CEO")


if __name__ == "__main__":
    unittest.main()
