import unittest
from unittest.mock import patch

from weekly_close.news import company_pages
from weekly_close.news.company_pages import COMPANY_PAGES, fetch_company_page_releases, releases_from

PROTECTOR = COMPANY_PAGES["PROT.OL"]
SWEDENCARE = COMPANY_PAGES["SECARE.ST"]


def _protector(slug, day, title):
    """One release as Protector's page has it: the link is around the date and title."""
    return (
        f'<div><a href="/pressreleases/{slug}" class="x"><div>{day}</div><div>-</div><div>20:59</div>'
        f'<div>{title}</div><div>Read</div><svg><path d="M6"/></svg></a></div>'
    )


def _swedencare(slug, day, title):
    """One release as Swedencare's pages have it: the link comes after."""
    return (
        f'<div><small>{day}</small><p>{title}</p></div><a href="/en/press/{slug}">Read more</a>'
        f'<a href="https://storage.example/{slug}.pdf">Report</a>'
    )


PROTECTOR_PAGE = (
    '<nav><a href="/press-releases">Press releases</a></nav><script>var x = "January 1, 2027";</script>'
    + _protector("trade-1", "December 16, 2026", "Mandatory notification of trade - Protector Forsikring ASA")
    + _protector("rate", "December 15, 2026", "PROT: Rentefastsettelse")
    + _protector("call", "November 27, 2026", "Protector Forsikring ASA: Exercise of call option &amp; more")
    + _protector("q3", "October 21, 2026", "Q3 2026: CR 82.7%, earnings per share NOK 10.2")
)


class ReleasesFromTests(unittest.TestCase):
    def test_link_before_the_date(self):
        releases = releases_from(PROTECTOR_PAGE, PROTECTOR.urls[0], PROTECTOR)
        self.assertEqual(
            [(r["pubDate"][:10], r["title"], r["link"].rsplit("/", 1)[1], r["type"]) for r in releases[2:]],
            [
                ("2026-11-27", "Protector Forsikring ASA: Exercise of call option & more", "call", "News"),
                ("2026-10-21", "Q3 2026: CR 82.7%, earnings per share NOK 10.2", "q3", "FinancialReport"),
            ],
        )
        self.assertTrue(releases[0]["link"].startswith("https://investor.protectorforsikring.no/pressreleases/"))

    def test_link_after_the_date(self):
        page = (
            '<a href="/en/press/new-targets">New financial targets</a>'
            + _swedencare("update", "December 08, 2026", "Invitation to update")
            + "<p>January 28, 2027</p><p>Year-end report</p>"  # a calendar date without a release
            + _swedencare("q3", "October 21, 2026", "Interim Report Q3 2026")
        )
        releases = releases_from(page, SWEDENCARE.urls[0], SWEDENCARE)
        self.assertEqual(
            [(r["title"], r["link"]) for r in releases],
            [
                ("Invitation to update", "https://www.swedencare.com/en/press/update"),
                ("Interim Report Q3 2026", "https://www.swedencare.com/en/press/q3"),
            ],
        )

    def test_links_to_other_sites_are_left_out(self):
        page = '<small>December 08, 2026</small><p>Title</p><a href="https://evil.example/en/press/x">Read</a>'
        self.assertEqual(releases_from(page, SWEDENCARE.urls[0], SWEDENCARE), [])


class FetchTests(unittest.TestCase):
    def test_routine_notices_are_left_out(self):
        with patch.object(company_pages, "_get", return_value=PROTECTOR_PAGE):
            releases = fetch_company_page_releases("prot.ol")
        self.assertEqual([r["link"].rsplit("/", 1)[1] for r in releases], ["call", "q3"])

    def test_a_release_sent_twice_shows_once(self):
        page = "".join(_protector(slug, "October 27, 2026", "Ex dividend NOK 5.00 today") for slug in ("b", "a"))
        with patch.object(company_pages, "_get", return_value=page):
            self.assertEqual([r["link"][-2:] for r in fetch_company_page_releases("PROT.OL")], ["/b"])

    def test_a_release_on_two_pages_shows_once_and_one_page_may_fail(self):
        front = _swedencare("q3", "October 21, 2026", "Swedencare AB (publ) INTERIM REPORT")
        reports = _swedencare("q3", "October 21, 2026", "Interim Report Q3 2026") + _swedencare(
            "q2", "July 22, 2026", "Half Year Report Q2 2026"
        )
        with patch.object(company_pages, "_get", side_effect=[front, reports]):
            releases = fetch_company_page_releases("SECARE.ST")
        self.assertEqual(
            [r["title"] for r in releases], ["Swedencare AB (publ) INTERIM REPORT", "Half Year Report Q2 2026"]
        )
        with (
            patch.object(company_pages, "_get", side_effect=[OSError("down"), reports]),
            self.assertLogs("weekly_close.news.company_pages", "WARNING"),
        ):
            self.assertEqual(len(fetch_company_page_releases("SECARE.ST")), 2)

    def test_a_page_without_releases_is_reported(self):
        with (
            patch.object(company_pages, "_get", return_value="<p>New site</p>"),
            self.assertLogs("weekly_close.news.company_pages", "WARNING") as logs,
        ):
            self.assertEqual(fetch_company_page_releases("PROT.OL"), [])
        self.assertIn("may have changed", logs.output[0])

    def test_other_companies_cost_no_request(self):
        with patch.object(company_pages, "_get") as get:
            self.assertEqual(fetch_company_page_releases("VOLV-B.ST"), [])
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
