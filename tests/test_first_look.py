import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from weekly_close import first_look
from weekly_close.history import StockRecord, WeekRecord, save_week, stocks_seen_before
from weekly_close.report.first_look import business_line, lines
from weekly_close.report.model import BusinessYear, Company, FirstLook, StockSnapshot
from weekly_close.report.render import render_stock_markdown

ENDS = [pd.Timestamp(f"{year}-12-31") for year in (2025, 2024, 2023, 2022, 2021)]
INCOME = pd.DataFrame(
    {end: values for end, values in zip(ENDS, (
        [155e9, 10.9e9, 5.1e9], [162e9, 10.5e9, 5.2e9], [157e9, 9.6e9, 1.3e9], [133e9, 7.6e9, 4.3e9], [None] * 3), strict=True)},
    index=["Operating Revenue", "Operating Income", "Net Income"],
)
BALANCE = pd.DataFrame({ENDS[0]: [573e6], ENDS[3]: [365e6]}, index=["Ordinary Shares Number"])


def history(first, low, last, start="2016-12-01", splits=None):
    days = pd.date_range(start, "2026-12-01", freq="W-TUE", tz="Europe/Stockholm")
    closes = pd.Series(float(first), index=days)
    closes.iloc[-60], closes.iloc[-1] = low, last
    frame = pd.DataFrame({"Close": closes, "Stock Splits": 0.0})
    if splits:
        frame.loc[frame.index[-splits], "Stock Splits"] = 4.0
    return frame


def look(**changes):
    given = {"income": INCOME, "balance": BALANCE, "history": history(100, 50, 200), "index_history": history(10, 9, 14),
             "index_name": "the Stockholm index", "currency": "SEK"}
    return first_look.first_look_from(**(given | changes))


class TestNumbers(unittest.TestCase):
    def test_years_run_forward_and_skip_the_empty_one(self):
        self.assertEqual([y.year for y in look().years], [2022, 2023, 2024, 2025])
        self.assertEqual(look().years[-1], BusinessYear(2025, 155e9, 10.9e9, 5.1e9))

    def test_banks_and_investment_companies_get_net_profit_only(self):
        self.assertEqual(look(margins=False).years[0], BusinessYear(2022, None, None, 4.3e9))

    def test_prices_cover_five_years_at_most(self):
        found = look()
        self.assertEqual(found.price_years, 5.0)
        self.assertAlmostEqual(found.price_change, 1.0)
        self.assertAlmostEqual(found.worst_fall, -0.5)
        self.assertAlmostEqual(found.index_change, 0.4)

    def test_the_index_is_counted_from_the_stocks_first_day(self):
        moved = history(10, 9, 14)
        moved.loc[moved.index < "2024-06-01", "Close"] = 5.0
        found = look(history=history(100, 50, 200, start="2024-06-04"), index_history=moved)
        self.assertAlmostEqual(found.index_change, 0.4)
        self.assertEqual(found.price_years, 2.5)

    def test_a_short_index_or_price_history_is_not_compared(self):
        self.assertIsNone(look(index_history=history(10, 9, 14, start="2024-01-02")).index_change)
        self.assertIsNone(look(history=history(100, 50, 200).tail(20)).price_change)

    def test_the_share_count_is_left_out_after_a_split(self):
        self.assertAlmostEqual(look().shares_change, 573 / 365 - 1)
        self.assertIsNone(look(history=history(100, 50, 200, splits=100)).shares_change)

    def test_nothing_known(self):
        self.assertIsNone(look(income=None, history=None))

    def test_fetch_never_raises(self):
        with patch.object(first_look.yahoo, "info", side_effect=RuntimeError("down")), self.assertLogs(first_look.log, "WARNING"):
            self.assertIsNone(first_look.fetch_first_look("ABC.ST"))


class TestWords(unittest.TestCase):
    def test_a_company_with_sales(self):
        self.assertEqual(lines(look()), [
            "Sales grew from 133.0B in 2022 to 155.0B SEK in 2025, about 5% a year.",
            "The operating margin was 7.0% in 2025, against 5.7% in 2022.",
            "There are 57% more shares than in 2022, so each one owns a smaller part of the company.",
            "With dividends, the share is up 100% in the last 5 years; the Stockholm index is up 40%, its dividends not "
            "counted. At its worst it was 50% below an earlier high.",
        ])

    def test_a_share_that_multiplied_and_an_index_with_dividends(self):
        text = lines(look(history=history(100, 80, 676), index_dividends=True))[-1]
        self.assertEqual(text, "With dividends, the share is worth 6.8 times what it was 5 years ago; the Stockholm index "
                               "is up 40%. At its worst it was 20% below an earlier high.")

    def test_losses_are_named(self):
        found = FirstLook(years=[BusinessYear(2022, net_profit=-75e9), BusinessYear(2023, net_profit=127e9)], currency="SEK")
        self.assertEqual(lines(found), ["Net profit was 127.0B SEK in 2023. It made a loss in 2022."])

    def test_hardly_any_sales_and_many_new_shares(self):
        years = [BusinessYear(2023, 24e6, 5e6), BusinessYear(2024, 20e6, 4e6), BusinessYear(2025, 117e3, -2.3e9)]
        text = " ".join(lines(FirstLook(years=years, currency="SEK", shares_change=11.4)))
        self.assertNotIn("margin", text)
        self.assertIn("There are 12.4 times as many shares as in 2023", text)

    def test_a_loss_every_year(self):
        found = FirstLook(years=[BusinessYear(2024, net_profit=-7e9), BusinessYear(2025, net_profit=-3e9)], currency="SEK")
        self.assertEqual(lines(found), ["It made a loss every year from 2024 to 2025."])
        found.years.append(BusinessYear(2026, net_profit=1e9))
        self.assertEqual(lines(found), ["Net profit was 1.0B SEK in 2026. It made a loss in 2024 and 2025."])

    def test_the_first_sentence_of_the_profile(self):
        self.assertEqual(business_line("Saab AB (publ) makes aircraft. The company was founded in 1937."), "Saab AB (publ) makes aircraft.")
        self.assertEqual(business_line("Apple Inc. designs phones. It also sells apps"), "Apple Inc. designs phones.")
        self.assertIsNone(business_line(None))

    def test_the_section_is_in_the_report(self):
        stock = StockSnapshot("SECU-B.ST", currency="SEK", company=Company(summary="Guards things. And more."), first_look=look())
        text = render_stock_markdown(stock)
        self.assertIn("### First look: new on your list\n\n- Guards things.\n- Sales grew", text)
        self.assertIn("| 2024 | 162.0B SEK | 6.48% | 5.2B SEK |\n| 2025 | 155.0B SEK | 7.03% | 5.1B SEK |\n\n#", text)
        stock.first_look = look(margins=False)
        self.assertIn("| Year | Net profit |", render_stock_markdown(stock))


class TestWhatIsNew(unittest.TestCase):
    def test_a_stock_is_new_until_a_later_week(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertIsNone(stocks_seen_before("2026-49", folder))
            save_week(WeekRecord(47, 2026, "", {"OLD.ST": StockRecord()}), folder)
            save_week(WeekRecord(48, 2026, "", {"NEW.ST": StockRecord()}), folder)
            self.assertEqual(stocks_seen_before("2026-48", folder), {"OLD.ST"})
            self.assertEqual(stocks_seen_before("2026-49", folder), {"OLD.ST", "NEW.ST"})


if __name__ == "__main__":
    unittest.main()
