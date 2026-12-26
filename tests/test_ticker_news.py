import unittest
from datetime import datetime, UTC
from unittest.mock import MagicMock, patch

from weekly_close import company_data
from weekly_close.company_data import fetch_ticker_news


NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def article(title, published="2026-12-20T08:00:00Z", **content):
    """One item in the shape yfinance returns (Ticker._parse_news_asset)."""
    return {"id": title, "content": {
        "id": title, "contentType": "STORY", "title": title, "pubDate": published,
        "provider": {"displayName": "Reuters", "url": "https://reuters.com"},
        "canonicalUrl": {"url": f"https://a/{title}"}, "clickThroughUrl": None, **content,
    }}


class TickerNewsTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(company_data, "_news_service_down", False)
        patcher.start()
        self.addCleanup(patcher.stop)

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_items_are_cleaned_and_limited(self, ticker_class):
        ticker_class.return_value.get_news.return_value = [
            {"title": " First ", "publisher": "Reuters", "link": "https://a"},
            {"title": "", "publisher": "x"},
            "not a dict",
            {"title": "Second"},
        ]
        items = fetch_ticker_news("ABC", max_items=4)
        self.assertEqual([item["title"] for item in items], ["First", "Second"])
        self.assertEqual(items[1]["publisher"], "unknown")

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_items_nested_under_content_are_read(self, ticker_class):
        ticker_class.return_value.get_news.return_value = [
            article("One"),
            article("Two", provider=None, canonicalUrl=None, clickThroughUrl={"url": "https://click"}),
            article("Three", provider="text", canonicalUrl="text"),
            article(None),
            {"id": "x", "content": None},
        ]
        items = fetch_ticker_news("ABC", now=NOW)
        self.assertEqual(
            [(item["title"], item["publisher"], item["link"]) for item in items],
            [("One", "Reuters", "https://a/One"), ("Two", "unknown", "https://click"), ("Three", "unknown", "")],
        )

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_old_items_are_left_out_before_the_limit(self, ticker_class):
        ticker_class.return_value.get_news.return_value = [
            article("Old", "2026-09-01T08:00:00Z"), article("Undated", None), article("Fresh"), article("Extra"),
        ]
        items = fetch_ticker_news("ABC", max_items=2, now=NOW)
        self.assertEqual([item["title"] for item in items], ["Undated", "Fresh"])

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_old_items_in_the_older_shape_are_left_out(self, ticker_class):
        ticker_class.return_value.get_news.return_value = [
            {"title": "Old", "providerPublishTime": datetime(2026, 9, 1, tzinfo=UTC).timestamp()},
            {"title": "Fresh", "providerPublishTime": datetime(2026, 12, 20, tzinfo=UTC).timestamp()},
            {"title": "Odd date", "providerPublishTime": "x"},
        ]
        self.assertEqual([item["title"] for item in fetch_ticker_news("ABC", now=NOW)], ["Fresh", "Odd date"])

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_one_request_when_the_feed_is_empty(self, ticker_class):
        ticker_class.return_value.get_news.return_value = []
        self.assertEqual(fetch_ticker_news("ABC"), [])
        ticker_class.return_value.get_news.assert_called_once()

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_service_down_skips_the_rest_of_the_run(self, ticker_class):
        ticker_class.return_value.get_news.side_effect = RuntimeError("*** YAHOO! FINANCE IS CURRENTLY DOWN! ***")
        self.assertEqual(fetch_ticker_news("ABC"), [])
        self.assertEqual(fetch_ticker_news("DEF"), [])
        self.assertEqual(ticker_class.call_count, 1)

    @patch("weekly_close.yahoo.yf.Ticker")
    def test_other_errors_do_not_stop_later_stocks(self, ticker_class):
        good = MagicMock()
        good.get_news.return_value = [{"title": "News"}]
        bad = MagicMock()
        bad.get_news.side_effect = ValueError("bad response")
        ticker_class.side_effect = [bad, good]
        self.assertEqual(fetch_ticker_news("ABC"), [])
        self.assertEqual(len(fetch_ticker_news("DEF")), 1)


if __name__ == "__main__":
    unittest.main()
