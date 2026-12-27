import unittest
from unittest.mock import patch

from weekly_close.news.cision import (
    _classify_announcement,
    _is_financial_report,
    company_search_name,
    fetch_company_press_releases,
    filter_by_issuer,
)


def _item(slug, title, date="2026-11-30T12:00:00+00:00"):
    return {
        "title": title,
        "link": f"https://news.cision.com/{slug}/r/{title.lower().replace(' ', '-')},c1",
        "pubDate": date,
        "description": None,
    }


# Shaped like a real Cision search for "Volvo Car AB": the company's own
# releases mixed with releases from related and unrelated issuers.
SEARCH_RESULTS = [
    _item("volvo-car-uk", "EX60 wins award", "2026-12-01T15:00:00+00:00"),
    _item("volvo-car-ab--publ-", "Volvo Cars reports sales", "2026-12-02T08:00:00+00:00"),
    _item("ab-volvo", "New number of votes in AB Volvo", "2026-11-30T12:00:00+00:00"),
    _item("volvo-car-ab--publ-", "Volvo Cars Q3 2026", "2026-10-23T05:00:00+00:00"),
    _item("business-region-goteborg", "Gothenburg ties with India", "2026-12-02T10:00:00+00:00"),
]


class TestCompanySearchName(unittest.TestCase):
    def test_drops_publ_and_share_class(self):
        self.assertEqual(company_search_name("AB Volvo (publ)"), "AB Volvo")
        self.assertEqual(company_search_name("Volvo Car AB (publ.)"), "Volvo Car AB")
        self.assertEqual(company_search_name("Volvo Car AB ser. B"), "Volvo Car AB")

    def test_keeps_names_that_only_look_like_suffixes(self):
        self.assertEqual(company_search_name("Laser B Corp"), "Laser B Corp")
        self.assertIsNone(company_search_name(None))
        self.assertIsNone(company_search_name("  "))


class TestFilterByIssuer(unittest.TestCase):
    def test_keeps_only_the_best_matching_issuer(self):
        kept = filter_by_issuer(SEARCH_RESULTS, "Volvo Car AB")
        self.assertEqual({item["title"] for item in kept}, {"Volvo Cars reports sales", "Volvo Cars Q3 2026"})

    def test_prefers_exact_issuer_over_sibling_companies(self):
        kept = filter_by_issuer(SEARCH_RESULTS, "AB Volvo")
        self.assertEqual([item["title"] for item in kept], ["New number of votes in AB Volvo"])

    def test_folds_accents(self):
        items = [_item("goteborg-energi", "Energy news")]
        self.assertEqual(len(filter_by_issuer(items, "Göteborg Energi AB")), 1)

    def test_returns_nothing_rather_than_other_companies_news(self):
        self.assertEqual(filter_by_issuer(SEARCH_RESULTS, "Pandora A/S"), [])
        self.assertEqual(filter_by_issuer(SEARCH_RESULTS, "AB (publ)"), [])


class TestFetchCompanyPressReleases(unittest.TestCase):
    @patch("weekly_close.news.cision.fetch_article_text")
    @patch("weekly_close.news.cision.fetch_rss")
    def test_filters_sorts_classifies_without_fetching_content(self, rss_mock, article_mock):
        rss_mock.return_value = [dict(item) for item in SEARCH_RESULTS]
        items = fetch_company_press_releases("Volvo Car AB", max_items=5, fetch_content=False)

        self.assertEqual([item["title"] for item in items], ["Volvo Cars reports sales", "Volvo Cars Q3 2026"])
        self.assertEqual([item["type"] for item in items], ["News", "FinancialReport"])
        article_mock.assert_not_called()
        self.assertIn("q=Volvo+Car+AB", rss_mock.call_args[0][0])

    @patch("weekly_close.news.cision.fetch_rss")
    def test_ticker_is_a_fallback_search_term(self, rss_mock):
        rss_mock.side_effect = [[], [dict(item) for item in SEARCH_RESULTS]]
        items = fetch_company_press_releases("Volvo Car AB", ticker="VOLCAR-B.ST", fetch_content=False)
        self.assertEqual(len(items), 2)
        self.assertEqual(rss_mock.call_count, 2)

    @patch("weekly_close.news.cision._is_pdf_url", return_value=False)
    @patch("weekly_close.news.cision.fetch_article_text", return_value="Full text")
    @patch("weekly_close.news.cision.fetch_rss")
    def test_fetch_content_adds_text(self, rss_mock, _article, _pdf):
        rss_mock.return_value = [dict(item) for item in SEARCH_RESULTS]
        items = fetch_company_press_releases("Volvo Car AB", max_items=1)
        self.assertEqual(items[0]["content"], "Full text")

    def test_empty_name_makes_no_request(self):
        with patch("weekly_close.news.cision.fetch_rss") as rss_mock:
            self.assertEqual(fetch_company_press_releases(""), [])
            rss_mock.assert_not_called()


class TestFinancialReportDetection(unittest.TestCase):
    def test_detects_report_titles(self):
        for title in (
            "Interim report January – September 2026 Sweco AB (publ)",
            "H & M Hennes & Mauritz AB Nine-month report 2026",
            "Volvo Group – the third quarter 2026",
            "Volvo Cars Q3 2026: taking decisive action",
            "Year-end report 2026",
            "Interim report Q2 2026: new financial targets",
            "Bravida delårsrapport januari–september",
        ):
            self.assertTrue(_is_financial_report(title), title)

    def test_ignores_other_titles(self):
        for title in (
            "New number of votes in AB Volvo", "AQ1 sensor launched", "", None,
            "Invitation to Epiroc’s results presentation for Q4 2026 on January 26",
            "Inbjudan till presentation av delårsrapport",
            "Securitas AB to publish the Interim Report July-September 2026 on October 23, 2026",
            "Q3 report 2026 and invitation to the conference call October 22",
            "Bolaget publicerar delårsrapport för tredje kvartalet den 23 oktober",
            "Securitas sets 2030 strategy with updated financial targets to accelerate earnings growth",
        ):
            self.assertFalse(_is_financial_report(title), title)


class ComingQuarterTests(unittest.TestCase):
    def test_a_forecast_for_a_coming_quarter_is_not_a_report(self):
        title = "BTS Group expects significant increase in revenue in Q1 2027"
        self.assertEqual(_classify_announcement(title, "2026-12-14T07:00:00Z"), "News")
        self.assertEqual(_classify_announcement(title, "2027-04-01T07:00:00Z"), "FinancialReport")
        self.assertEqual(_classify_announcement("Volvo Cars Q4 2026", "2027-02-05T07:00:00Z"), "FinancialReport")
        self.assertEqual(_classify_announcement("Growth in Q3", "2026-11-04T07:00:00Z"), "FinancialReport")
        self.assertEqual(_classify_announcement("Volvo Cars Q3 2026", None), "FinancialReport")


if __name__ == "__main__":
    unittest.main()
