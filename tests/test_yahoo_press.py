import unittest
from unittest.mock import patch

from weekly_close.news.yahoo_press import fetch_yahoo_press_releases, releases_from


def _item(title, summary="", published="2026-12-14T07:00:00Z", url="https://finance.yahoo.com/a.html"):
    """One item in the shape yfinance returns."""
    return {"id": title, "content": {
        "title": title, "summary": summary, "description": None, "pubDate": published,
        "provider": {"displayName": "GlobeNewswire"}, "canonicalUrl": {"url": url},
    }}


# Shaped like Yahoo's lists for BTS Group and Pandora in December 2026.
MARKET_RESEARCH = _item(
    "Global Sales Training Services Market 2026",
    'Dublin (GLOBE NEWSWIRE) -- "Sales Training Services Market Global Report 2026" has been added. ' + "x " * 100
    + "Companies featured: BTS Group AB, Franklin Covey.",
)


class ReleasesFromTests(unittest.TestCase):
    def test_keeps_the_companys_own_releases(self):
        items = [
            _item("Bulletin from BTS Group AB's Extraordinary General Meeting", published="2026-11-06T16:20:00Z"),
            MARKET_RESEARCH,
            _item("BTS signs AI deal", "STOCKHOLM, SWEDEN - BTS Group AB (publ), a consultancy"),
        ]
        releases = releases_from(items, "BTS Group AB")
        self.assertEqual(
            [release["title"] for release in releases],
            ["BTS signs AI deal", "Bulletin from BTS Group AB's Extraordinary General Meeting"],
        )
        self.assertEqual(releases[0]["type"], "News")
        self.assertEqual(releases[0]["link"], "https://finance.yahoo.com/a.html")

    def test_market_research_that_names_the_company_early_is_left_out(self):
        research = _item(
            "Pet Longevity Supplement Market Forecast to Grow from $2.26 Billion (2026) to $3.1 Billion",
            "Preventive care is driving growth. Featured companies include Swedencare AB.",
        )
        in_title = _item(
            "Pet Supplement Market Forecast to 2030, Profiling Mars, Elanco and Swedencare",
            '"Pet Supplement Market Global Report 2026" has been added to ResearchAndMarkets.com\'s offering.',
        )
        own = _item("Swedencare gains market share", "Report for the quarter")
        releases = releases_from([research, in_title, own], "Swedencare AB")
        self.assertEqual([r["title"] for r in releases], ["Swedencare gains market share"])

    def test_name_is_matched_as_whole_words_without_the_legal_form(self):
        items = [_item("Major shareholder announcement", "Pandora A/S hereby announces"), _item("Pandoras box opens")]
        self.assertEqual(len(releases_from(items, "Pandora A/S")), 1)
        self.assertEqual(releases_from(items, "AB (publ)"), [])

    def test_the_same_release_from_two_newswires_shows_once(self):
        report = "Securitas AB Interim Report Q3 2026"
        items = [
            _item(report, published="2026-10-23T11:00:00Z", url="https://a"),
            _item(report, published="2026-10-23T11:05:00Z", url="https://b"),
            _item(report, published="2026-10-24T11:00:00Z", url="https://c"),
        ]
        self.assertEqual([r["link"] for r in releases_from(items, "Securitas AB")], ["https://c", "https://a"])

    def test_odd_items_are_skipped(self):
        odd = [None, "x", {"content": None}, {"content": {"title": 5}}, {"content": {"title": "Pandora", "canonicalUrl": 3}}]
        self.assertEqual([r["title"] for r in releases_from(odd, "Pandora A/S")], ["Pandora"])
        self.assertEqual(releases_from(None, "Pandora A/S"), [])

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_fetch_never_raises(self, ticker_class):
        ticker_class.return_value.get_news.side_effect = RuntimeError("down")
        with self.assertLogs("weekly_close.news.yahoo_press", "WARNING"):
            self.assertEqual(fetch_yahoo_press_releases("Pandora A/S", "PNDORA.CO"), [])


if __name__ == "__main__":
    unittest.main()
