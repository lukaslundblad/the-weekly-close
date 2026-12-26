"""How the stocks have done this year, and the look back at a finished one."""
import datetime as dt
import unittest
from unittest.mock import patch

import pandas as pd

from weekly_close.report import builder
from weekly_close.report.model import WeeklyReport, YearReview, YearStock
from weekly_close.report.render import render_email_html, render_email_text, render_html, render_markdown, render_web_edition
from weekly_close.report.year import this_year_change, year_lines, year_note, year_review, year_stock, year_to_review


def history(*pairs, dividends=None):
    index = pd.DatetimeIndex([pd.Timestamp(day, tz="Europe/Stockholm") for day, _ in pairs])
    frame = pd.DataFrame({"Close": [float(close) for _, close in pairs]}, index=index)
    if dividends is not None:
        frame["Dividends"] = dividends
    return frame


STOCK = history(("2025-12-29", 90), ("2025-12-30", 100), ("2026-01-02", 110), ("2026-01-05", 120), ("2026-01-09", 121),
                ("2026-01-16", 96.8), ("2026-12-28", 140), ("2026-12-30", 150), dividends=[0, 5, 0, 0, 0, 1.5, 1.5, 0])
INDEX = history(("2025-12-30", 1000), ("2026-01-02", 1005), ("2026-06-01", 1050), ("2026-12-30", 1100))
FALLEN = history(("2025-12-30", 100), ("2026-01-02", 99), ("2026-01-09", 90), ("2026-12-30", 80))
LISTED_IN_JUNE = history(("2026-06-01", 50), ("2026-12-30", 60))


class TestThisYear(unittest.TestCase):
    def test_counts_from_the_last_close_of_the_year_before(self):
        self.assertAlmostEqual(this_year_change(STOCK, dt.date(2026, 12, 31)), 0.5)

    def test_nothing_before_the_first_close_or_for_a_new_listing_or_without_prices(self):
        self.assertIsNone(this_year_change(STOCK, dt.date(2027, 1, 3)))
        self.assertIsNone(this_year_change(LISTED_IN_JUNE, dt.date(2026, 12, 31)))
        self.assertIsNone(this_year_change(None, dt.date(2026, 12, 31)))
        self.assertIsNone(this_year_change(pd.DataFrame({"Close": [1.0, 2.0]}), dt.date(2026, 12, 31)))


class TestYearReview(unittest.TestCase):
    def test_exactly_one_sunday_a_year_looks_back(self):
        sundays = [dt.date(2027, 1, 3) + dt.timedelta(days=7 * n) for n in range(52 * 12)]
        years = [year for day in sundays if (year := year_to_review(day))]
        self.assertEqual(years, list(range(2026, 2026 + len(years))))

    def test_weeks_and_dividends(self):
        row = year_stock("ABC.ST", STOCK, 2026, "SEK")
        self.assertAlmostEqual(row.worst_week, -0.2)
        self.assertEqual(row.worst_week_end, "2026-01-16")
        self.assertEqual(row.best_week_end, "2026-12-30")  # the last trading day, not Friday 1 January
        self.assertEqual(row.dividends, 3.0)

    def test_lines(self):
        review = year_review(2026, {"DOWN.ST": FALLEN, "NEW.ST": LISTED_IN_JUNE, "UP.ST": STOCK}, {}, "OMXS30", INDEX)
        self.assertEqual([row.ticker for row in review.stocks], ["UP.ST", "DOWN.ST", "NEW.ST"])
        lines = year_lines(review)
        self.assertEqual(
            lines[0],
            "**Your watchlist:** 1 of 2 stocks rose in 2026. The same amount in each from the start of the year returned "
            "+15.00%, against +10.00% for OMXS30. 1 of the 2 did better than OMXS30.",
        )
        self.assertEqual(lines[1], "**Best and worst:** UP.ST +50.00%, DOWN.ST -20.00%.")
        self.assertIn("UP.ST -20.00% in the week to 16 January", lines[2])
        self.assertIn("A dash means", year_note(review))
        self.assertNotIn("exchange rates", year_note(review))
        review.stocks[0].currency, review.stocks[1].currency = "SEK", "NOK"
        self.assertIn("exchange rates", year_note(review))

    def test_no_review_without_a_whole_year(self):
        self.assertIsNone(year_review(2026, {"NEW.ST": LISTED_IN_JUNE, "GONE.ST": None}, {}))

    def test_every_edition_shows_it(self):
        review = YearReview(2026, [YearStock("ABC.ST", "SEK", 0.5, 0.1, "2026-02-06", -0.2, "2026-01-16", 3.0), YearStock("NEW.ST")])
        report = WeeklyReport("2027-01-03 07:30:00", 53, 2026, "2026-12-30", year=review)
        report = WeeklyReport.from_json(report.to_json())
        for name, text in {
            "markdown": render_markdown(report), "html": render_html(report), "web": render_web_edition(report),
            "email html": render_email_html(report), "email text": render_email_text(report),
        }.items():
            with self.subTest(name):
                self.assertIn("the year 2026", text.lower())
                self.assertIn("in the week to 6 February", text)

    def test_the_builder_asks_for_it_only_in_january(self):
        with patch.object(builder, "fetch_stock_data", return_value=STOCK) as fetch, patch.object(
            builder, "fetch_stock_metrics", return_value={"currency": "SEK"}
        ), patch.object(builder, "_select_best_index_history", return_value=("^OMX", INDEX)):
            self.assertIsNone(builder.collect_year_review(["ABC.ST"], dt.date(2026, 12, 27)))
            fetch.assert_not_called()
            self.assertEqual(builder.collect_year_review(["ABC.ST"], dt.date(2027, 1, 3)).stocks[0].dividends, 3.0)


if __name__ == "__main__":
    unittest.main()
