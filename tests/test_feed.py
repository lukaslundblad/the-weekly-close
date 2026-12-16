import unittest
import xml.etree.ElementTree as ET

from weekly_close.web.feed import render_feed, site_url
from weekly_close.web.site import Edition

ATOM = "{http://www.w3.org/2005/Atom}"


def _edition(week, summary=()):
    return Edition(slug=f"2026-{week:02d}", week=week, week_year=2026, prices_as_of="2026-12-04", stocks=3,
                   summary=list(summary), generated=f"2026-12-0{week - 44} 07:30:00")


class TestFeed(unittest.TestCase):
    def test_valid_atom_with_one_entry_per_week(self):
        text = render_feed([_edition(49, ["**Markets:** OMXS30 +1.2% & <rising>"]), _edition(48)],
                           "https://example.pages.dev/")
        root = ET.fromstring(text)
        entries = root.findall(f"{ATOM}entry")
        self.assertEqual([e.find(f"{ATOM}title").text for e in entries], ["Week 49, 2026", "Week 48, 2026"])
        self.assertEqual(entries[0].find(f"{ATOM}link").get("href"), "https://example.pages.dev/2026-49/")
        self.assertEqual(entries[0].find(f"{ATOM}updated").text, "2026-12-05T07:30:00+01:00")
        self.assertEqual(root.find(f"{ATOM}updated").text, "2026-12-05T07:30:00+01:00")
        content = entries[0].find(f"{ATOM}content").text
        self.assertIn("<strong>Markets:</strong> OMXS30 +1.2% &amp; &lt;rising&gt;", content)
        self.assertEqual(entries[1].find(f"{ATOM}content").text, "<p>This week's edition.</p>")

    def test_relative_links_without_a_site_address(self):
        root = ET.fromstring(render_feed([_edition(49)]))
        self.assertEqual(root.find(f"{ATOM}entry/{ATOM}link").get("href"), "2026-49/")
        self.assertEqual(root.find(f"{ATOM}id").text, "tag:the-weekly-close,2026:feed")

    def test_empty_site(self):
        self.assertEqual(ET.fromstring(render_feed([])).findall(f"{ATOM}entry"), [])

    def test_site_url_from_the_environment(self):
        self.assertIsNone(site_url({}))
        self.assertEqual(site_url({"WEEKLY_CLOSE_EDITION_URL": "https://x.dev/latest/"}), "https://x.dev/")
        self.assertEqual(site_url({"WEEKLY_CLOSE_EDITION_URL": "https://x.dev"}), "https://x.dev/")


if __name__ == "__main__":
    unittest.main()
