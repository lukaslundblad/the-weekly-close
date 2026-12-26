import unittest
from datetime import date
from unittest.mock import patch

from weekly_close.news.buybacks import Repurchase, is_buyback_notice, merge_buyback_notices, repurchase_from
from weekly_close.news.cision import fetch_company_press_releases

TODAY = date(2026, 12, 25)


def notice(day, week):
    return {
        "title": f"Repurchase of shares in Bravida (week {week})",
        "link": f"https://news.cision.com/bravida-holding-ab/r/week-{week},c{week}",
        "pubDate": f"{day}T16:45:00+00:00",
        "description": None,
    }


# Shaped like Bravida's notices: the total row has no average price.
def bravida_text(shares, value):
    return (
        f"has initiated a program of maximum SEK 100 million. A total of {shares} ordinary shares were repurchased. "
        "Date Aggregate volume (number of shares) Weighted average price (SEK) Total transaction value (SEK) "
        f"17 December 2026 10,000 151.7965 1,517,965 Total {shares} {value} As of 11 December 2026, the number of "
        "outstanding shares is 207,126,598"
    )


# Shaped like Essity's, with an average price and a second total since the start.
ESSITY_TEXT = (
    "Essity repurchased a total of 100,746 own Class B shares (ISIN: SE0009922164). Date Aggregated daily volume "
    "(no. of shares): Weighted average price per day (SEK): Total daily transaction value (SEK): December 18, 2026 "
    "31,516 290.9762 9,170,406 Total accumulated during week 51 2026 100,746 291.9241 29,410,186 Total accumulated "
    "during the buyback program 8,218,318 270.1823 2,220,443,869 All purchases"
)


class TestBuybackNoticeTitles(unittest.TestCase):
    def test_routine_notices(self):
        for title in (
            "Repurchase of shares in Bravida 14 December – 18 December 2026 (week 51)",
            "Repurchase of shares in Bravida 21 – 28 August, 2026",
            "Buyback of Class B shares in Essity during week 51, 2026",
            "Återköp av aktier i Bravida vecka 51",
        ):
            self.assertTrue(is_buyback_notice(title), title)

    def test_other_news_stays_on_its_own(self):
        for title in (
            "Bravida initiates a buyback program of own ordinary shares of up to 100 MSEK",
            "Bravida repurchases shares 12 - 19 October, 2026, and concludes the company's share buyback programme",
            "Repurchases of shares in Betsson during week 18. The share buyback program now complete and closed",
            "Epiroc to utilize mandates to repurchase and sell shares",
            "Peab has completed the share buyback programme",
            "Interim report 1 January - 30 September 2026",
            None,
        ):
            self.assertFalse(is_buyback_notice(title), title)


class TestRepurchaseFrom(unittest.TestCase):
    def test_reads_shares_and_amount(self):
        self.assertEqual(repurchase_from(bravida_text("49,594", "7,468,434")), Repurchase(49594, 7468434, "SEK"))
        self.assertEqual(repurchase_from(ESSITY_TEXT), Repurchase(100746, 29410186, "SEK"))

    def test_table_may_write_the_count_with_spaces(self):
        text = bravida_text("49,927", "7,382,213").replace("Total 49,927", "Total 49&nbsp;927")
        self.assertEqual(repurchase_from(text), Repurchase(49927, 7382213, "SEK"))

    def test_no_amount_rather_than_a_wrong_one(self):
        text = ESSITY_TEXT.replace("week 51 2026 100,746 291.9241 29,410,186", "")
        self.assertEqual(repurchase_from(text), Repurchase(100746))
        self.assertIsNone(repurchase_from("The board has decided to use its mandate."))
        self.assertIsNone(repurchase_from(None))


class TestMergeBuybackNotices(unittest.TestCase):
    def setUp(self):
        self.contract = {"title": "Bravida wins contract", "link": "https://x/c", "pubDate": "2026-12-18T08:00:00+00:00"}
        self.items = [
            notice("2026-12-21", 51), self.contract, notice("2026-12-14", 50), notice("2026-12-07", 49),
            notice("2026-11-09", 45),
        ]
        self.texts = {
            self.items[0]["link"]: bravida_text("49,594", "7,468,434"),
            self.items[2]["link"]: bravida_text("49,927", "7,382,213"),
            self.items[3]["link"]: bravida_text("52,767", "7,996,408"),
        }

    def test_recent_notices_become_one_with_a_total(self):
        merged = merge_buyback_notices(self.items, self.texts.get, TODAY)
        self.assertEqual(
            [item["title"] for item in merged],
            ["Share buybacks: 152,288 shares for 22.8M SEK in total (3 notices since 7 December)",
             "Bravida wins contract"],
        )
        self.assertEqual((merged[0]["link"], merged[0]["pubDate"]), (self.items[0]["link"], self.items[0]["pubDate"]))

    def test_no_partial_total(self):
        del self.texts[self.items[2]["link"]]
        merged = merge_buyback_notices(self.items, self.texts.get, TODAY)
        self.assertEqual(merged[0]["title"], "Share buybacks: 3 notices since 7 December")

    def test_a_failing_fetch_does_not_lose_the_line(self):
        def fail(link):
            raise OSError("down")

        self.assertEqual(len(merge_buyback_notices(self.items, fail, TODAY)), 2)

    def test_a_single_notice_is_left_as_it_is(self):
        items = [self.items[0], self.contract]
        self.assertEqual(merge_buyback_notices(items, self.texts.get, TODAY), items)
        only_recent = merge_buyback_notices([self.items[0], self.contract, self.items[4]], self.texts.get, TODAY)
        self.assertEqual(only_recent, items)

    @patch("weekly_close.news.buybacks.BUYBACK_WINDOW_DAYS", 100_000)
    @patch("weekly_close.news.cision.fetch_article_text", return_value=bravida_text("10,000", "1,500,000"))
    @patch("weekly_close.news.cision.fetch_rss")
    def test_notices_leave_room_for_news(self, rss, _article):
        contract = {**self.contract, "link": "https://news.cision.com/bravida-holding-ab/r/contract,c1"}
        rss.return_value = [notice(f"2026-12-{day}", day) for day in range(10, 20)] + [contract]
        items = fetch_company_press_releases("Bravida Holding AB", max_items=5, fetch_content=False)
        self.assertEqual(len(items), 2)
        self.assertIn("100,000 shares for 15.0M SEK in total (10 notices", items[0]["title"])


if __name__ == "__main__":
    unittest.main()
