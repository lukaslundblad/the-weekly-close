"""Dividends per share: yearly totals, which years are finished, the trend and the next date."""
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

import pandas as pd

from weekly_close.dividends import dividends_from, fetch_dividends
from weekly_close.report.dividends import change, next_text, pays, trend_text, years_text
from weekly_close.report.explain import dividend_line

TWICE = [
    (date(2024, 5, 8), 3.6), (date(2024, 11, 8), 1.2), (date(2025, 5, 8), 3.75), (date(2025, 11, 7), 1.45),
    (date(2026, 5, 8), 4.0), (date(2026, 11, 6), 1.6),
]


def yearly(*amounts, last=2026):
    first = last - len(amounts) + 1
    return [(date(first + n, 5, 4), amount) for n, amount in enumerate(amounts)]


class DividendsFromTests(unittest.TestCase):
    def test_payments_are_added_up_per_year(self):
        found = dividends_from(TWICE, date(2026, 12, 26))
        self.assertEqual([(y.year, y.amount, y.payments) for y in found.years],
                         [(2024, 4.8, 2), (2025, 5.2, 2), (2026, 5.6, 2)])
        self.assertEqual((found.last_day, found.last_amount, found.this_year, found.months),
                         ("2026-11-06", 1.6, None, [5, 11]))

    def test_a_half_paid_year_is_not_compared(self):
        found = dividends_from(TWICE[:5], date(2026, 6, 1))
        self.assertEqual(found.years[-1].year, 2025)
        self.assertEqual(found.this_year, 4.0)
        self.assertAlmostEqual(change(found), 5.2 / 4.8 - 1)

    def test_a_year_ends_when_last_years_dates_are_long_past(self):
        early = dividends_from(yearly(2.0, 2.0, last=2025), date(2026, 5, 20))
        late = dividends_from(yearly(2.0, 2.0, last=2025), date(2026, 8, 1))
        self.assertEqual((early.years[-1].year, trend_text(early)), (2025, "unchanged"))
        self.assertEqual((late.years[-1].year, trend_text(late)), (2026, "stopped"))
        self.assertFalse(pays(late))

    def test_a_skipped_year_is_a_zero(self):
        payments = [(date(2019, 4, 12), 4.5), (date(2021, 4, 14), 4.7), (date(2022, 4, 7), 4.9)]
        found = dividends_from(payments, date(2022, 12, 1))
        self.assertEqual([y.amount for y in found.years], [4.5, 0.0, 4.7, 4.9])
        self.assertEqual(trend_text(found), "raised")

    def test_a_one_off_payment_is_kept_apart(self):
        epiroc = [(date(2020, 5, 13), 1.2), (date(2020, 11, 30), 1.2), (date(2021, 4, 29), 1.25), (date(2021, 5, 14), 3.0),
                  (date(2021, 10, 27), 1.25), (date(2022, 4, 26), 1.5), (date(2022, 10, 21), 1.5)]
        found = dividends_from(epiroc, date(2022, 12, 1))
        self.assertEqual([(y.amount, y.extra) for y in found.years], [(2.4, 0.0), (2.5, 3.0), (3.0, 0.0)])
        # Three equal payments, or going from two to four, is no extra.
        pandora = [(date(2020, 3, 12), 9.0), (date(2021, 5, 12), 5.0), (date(2021, 8, 27), 5.0), (date(2021, 11, 15), 5.0),
                   (date(2022, 3, 11), 16.0)]
        self.assertEqual([y.extra for y in dividends_from(pandora, date(2023, 1, 2)).years], [0.0, 0.0, 0.0])

    def test_no_payments(self):
        found = dividends_from([], date(2026, 12, 26))
        self.assertEqual((found.years, trend_text(found), next_text(found)), ([], "", ""))
        self.assertFalse(pays(found))

    def test_only_a_coming_day_counts_as_next(self):
        today = date(2026, 12, 26)
        self.assertIsNone(dividends_from(TWICE, today, date(2026, 11, 6)).next_day)
        self.assertEqual(next_text(dividends_from(TWICE, today, date(2027, 5, 7))), "7 May 2027")
        self.assertEqual(next_text(dividends_from(TWICE, today)), "usually May, Nov")


class TrendTests(unittest.TestCase):
    def test_words(self):
        today = date(2026, 12, 26)
        for amounts, words in {
            (3.0, 3.25, 3.5, 3.75): "raised at least 3 years in a row",
            (4.0, 3.0, 3.25, 3.5): "raised 2 years in a row",
            (3.0, 3.0, 3.5): "raised",
            (6.1, 4.4): "cut",
            (3.8, 3.8): "unchanged",
            (3.8,): "",
        }.items():
            with self.subTest(amounts=amounts):
                self.assertEqual(trend_text(dividends_from(yearly(*amounts), today)), words)

    def test_earlier_years(self):
        found = dividends_from(TWICE, date(2026, 12, 26))
        self.assertEqual(years_text(found), "2024 4.80, 2025 5.20")

    def test_plain_line(self):
        found = dividends_from(yearly(6.1, 4.4), date(2026, 12, 26))
        start = "For every 100 kr of shares, the company paid about 1.4 kr in dividends over the last year"
        self.assertEqual(dividend_line(0.0137, "SEK", found), f"{start}: 4.4 kr a share, down from 6.1 kr the year before.")
        self.assertEqual(dividend_line(0.0137, "SEK", dividends_from(yearly(4.4), date(2026, 12, 26))), f"{start}.")


class FetchTests(unittest.TestCase):
    def _fetch(self, history, calendar=None, info=None):
        with (
            patch("weekly_close.dividends.fetch_history", return_value=history),
            patch("weekly_close.dividends.fetch_earnings_calendar", return_value=calendar or []),
            patch("weekly_close.dividends.yahoo.info", return_value=info or {}),
        ):
            return fetch_dividends("ABC.ST", date(2026, 12, 26))

    def test_reads_the_price_history(self):
        index = pd.DatetimeIndex(["2025-05-04", "2025-05-05", "2026-05-04"], tz="Europe/Stockholm")
        history = pd.DataFrame({"Close": [10.0, 10.0, 11.0], "Dividends": [1.0, 0.0, 1.5]}, index=index)
        found = self._fetch(history, [{"Ex-Dividend Date": "2027-05-04"}], {"payoutRatio": 0.4})
        self.assertEqual([y.amount for y in found.years], [1.0, 1.5])
        self.assertEqual((found.next_day, found.payout), ("2027-05-04", 0.4))

    def test_without_an_answer_it_is_not_known(self):
        self.assertIsNone(self._fetch(None))
        self.assertIsNone(self._fetch(pd.DataFrame({"Close": [1.0]})))
        with (
            patch("weekly_close.dividends.fetch_history", MagicMock(side_effect=RuntimeError("down"))),
            self.assertLogs("weekly_close.dividends", "WARNING"),
        ):
            self.assertIsNone(fetch_dividends("ABC.ST"))


if __name__ == "__main__":
    unittest.main()
