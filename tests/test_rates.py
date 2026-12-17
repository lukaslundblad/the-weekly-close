import unittest
from datetime import date

from weekly_close.rates import SERIES, fetch_rates, observations_from, rate_row
from weekly_close.report.formatting import format_basis_points


class TestParsing(unittest.TestCase):
    def test_list_and_single_object(self):
        payload = [{"date": "2026-12-04", "value": 1.75}, {"Date": "2026-11-27", "Value": "1.80"}, {"date": "x"}]
        self.assertEqual(observations_from(payload), [("2026-11-27", 1.8), ("2026-12-04", 1.75)])
        self.assertEqual(observations_from({"date": "2026-12-04", "value": 2}), [("2026-12-04", 2.0)])
        self.assertEqual(observations_from("nonsense"), [])


class TestRow(unittest.TestCase):
    def test_latest_and_change_over_a_week(self):
        pairs = [("2026-11-26", 2.00), ("2026-11-27", 1.95), ("2026-12-03", 1.90), ("2026-12-04", 1.85)]
        row = rate_row("X", pairs, date(2026, 12, 6))
        self.assertEqual(row.as_of, "2026-12-04")
        self.assertAlmostEqual(row.value, 0.0185)
        self.assertAlmostEqual(row.week_change, -0.001)

    def test_later_observations_are_ignored_and_short_history_has_no_change(self):
        row = rate_row("X", [("2026-12-03", 1.9), ("2026-12-09", 2.5)], date(2026, 12, 6))
        self.assertAlmostEqual(row.value, 0.019)
        self.assertIsNone(row.week_change)
        self.assertIsNone(rate_row("X", [], date(2026, 12, 6)))

    def test_basis_points(self):
        self.assertEqual(format_basis_points(-0.0005), "-5 bp")
        self.assertEqual(format_basis_points(0.0025), "+25 bp")
        self.assertEqual(format_basis_points(0.0), "0 bp")
        self.assertEqual(format_basis_points(None), "N/A")


class TestFetch(unittest.TestCase):
    def test_one_call_per_series_with_a_date_range(self):
        urls = []

        def get_json(url):
            urls.append(url)
            return [{"date": "2026-11-27", "value": 1.75}, {"date": "2026-12-04", "value": 1.75}]

        panel = fetch_rates(date(2026, 12, 4), get_json=get_json)
        self.assertEqual(len(urls), len(SERIES))
        self.assertEqual(urls[0], "https://api.riksbank.se/swea/v1/Observations/SECBREPOEFF/2026-11-13/2026-12-04")
        self.assertEqual([row.name for row in panel.rows], [name for _, name in SERIES])
        self.assertFalse(panel.failed)

    def test_failing_series_are_named_and_all_failing_marks_the_panel(self):
        def flaky(url):
            if "SEGVB10YC" in url:
                raise OSError("HTTP Error 429: Too Many Requests")
            return [{"date": "2026-12-04", "value": 1.0}]

        with self.assertLogs("weekly_close.rates", level="WARNING"):
            panel = fetch_rates(date(2026, 12, 4), get_json=flaky)
        self.assertEqual(panel.missing, ["Government bond, 10 years"])

        with self.assertLogs("weekly_close.rates", level="WARNING"):
            down = fetch_rates(date(2026, 12, 4), get_json=lambda url: (_ for _ in ()).throw(OSError("down")))
        self.assertTrue(down.failed)
        self.assertEqual(down.rows, [])


if __name__ == "__main__":
    unittest.main()
