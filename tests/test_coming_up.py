import unittest
from datetime import date
from unittest.mock import patch

from weekly_close.report.upcoming import coming_up_section, upcoming_events

TODAY = date(2026, 12, 4)  # a Friday


class UpcomingEventsTests(unittest.TestCase):
    def test_keeps_events_in_the_window_sorted_by_date(self):
        records = {
            "SWEC-B.ST": [{"Earnings Date": "2026-12-15", "Ex-Dividend Date": "2026-05-04"}],
            "VOLV-B.ST": [{"Earnings Date": "2026-12-08 – 2026-12-10"}],
            "BRAV.ST": [{"Earnings Date": "2027-02-01", "Ex-Dividend Date": "2026-12-04"}],
        }
        self.assertEqual(
            upcoming_events(records, TODAY),
            [
                (date(2026, 12, 4), "BRAV.ST", "goes ex-dividend"),
                (date(2026, 12, 8), "VOLV-B.ST", "reports results"),
                (date(2026, 12, 15), "SWEC-B.ST", "reports results"),
            ],
        )

    def test_ignores_missing_and_malformed_values(self):
        records = {"X.ST": [{"Earnings Date": None}, {"Ex-Dividend Date": "soon"}, {}], "Y.ST": []}
        self.assertEqual(upcoming_events(records, TODAY), [])

    def test_section_lists_events_and_is_empty_without_any(self):
        section = coming_up_section([(date(2026, 12, 8), "VOLV-B.ST", "reports results")])
        self.assertIn("## Coming up", section)
        self.assertIn("- **Tue 8 Dec:** VOLV-B.ST reports results", section)
        self.assertEqual(coming_up_section([]), "")


class BuildComingUpTests(unittest.TestCase):
    def test_a_failing_ticker_does_not_stop_the_others(self):
        from weekly_close.report import builder

        def calendar(ticker, max_items=3):
            if ticker == "BAD.ST":
                raise RuntimeError("Yahoo down")
            return [{"Earnings Date": "2026-12-09"}]

        with patch.object(builder, "fetch_earnings_calendar", side_effect=calendar):
            section = builder.build_coming_up(["BAD.ST", "GOOD.ST"], today=TODAY)
        self.assertIn("GOOD.ST reports results", section)
        self.assertNotIn("BAD.ST", section)


if __name__ == "__main__":
    unittest.main()
