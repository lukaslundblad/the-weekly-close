"""American CFO purchases, with the SEC's answers and Yahoo replaced."""
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from weekly_close import us_cfo
from weekly_close.report.model import CfoPurchase, UsCfoList, WeeklyReport
from weekly_close.report.render import render_html, render_markdown, render_web_edition

TODAY = date(2026, 12, 20)  # a Sunday
FOLDER = "edgar/daily-index/2026/QTR4"


def form(symbol="ABC", title="Chief Financial Officer", code="P", shares="1000", price="20.5", plan="0", person="DOE JANE", acquired="A"):
    return f"""<SEC-DOCUMENT><XML><?xml version="1.0"?>
<ownershipDocument><issuer><issuerTradingSymbol>{symbol}</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerName>{person}</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>false</isDirector><isOfficer>1</isOfficer><officerTitle>{title}</officerTitle></reportingOwnerRelationship></reportingOwner>
<aff10b5One>{plan}</aff10b5One>
<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-12-17</value></transactionDate>
<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>{shares}</value></transactionShares>
<transactionPricePerShare><value>{price}</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>{acquired}</value></transactionAcquiredDisposedCode></transactionAmounts>
<ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature>
</nonDerivativeTransaction></nonDerivativeTable></ownershipDocument></XML>"""


def index(*numbers):
    lines = [
        f"4                {name:<60}  123456      20261218    edgar/data/{cik}/0001-26-{number}.txt   "
        for number in numbers
        for name, cik in (("ABC INC", 1), ("DOE JANE", 2))
    ]
    return "\n".join(["Form Type   Company Name", *lines, "4/A              ABC INC   1   20261218    edgar/data/1/0001-26-9999.txt",
                      "424B2            BANK 4   1   20261218    edgar/data/1/0001-26-8888.txt"])


class Sec:
    """Stands in for the SEC: one filing day, Friday."""

    def __init__(self, forms, days=("20261218",)):
        self.forms, self.days, self.asked = forms, days, []

    def __call__(self, path):
        self.asked.append(path)
        if path.endswith("index.json"):
            return json.dumps({"directory": {"item": [{"name": f"form.{d}.idx"} for d in (*self.days, "20261201")] + [{"name": "company.20261218.idx"}]}})
        if path.endswith(".idx"):
            return index(*self.forms)
        answer = self.forms[path.rsplit("-", 1)[-1].removesuffix(".txt")]
        if isinstance(answer, Exception):
            raise answer
        return answer


def prices(close=21.0, volume=100_000):
    return pd.DataFrame({"Close": [close] * 60, "Volume": [volume] * 60})


class TestReading(unittest.TestCase):
    def test_a_purchase_by_the_cfo(self):
        (p,) = us_cfo.purchases_from_form(form(), "2026-12-18", "edgar/data/1/0001-26-5.txt")
        self.assertEqual((p.issuer, p.role, p.value, p.trade_date, p.related), ("ABC", "CFO", 20_500.0, "2026-12-17", False))
        self.assertEqual(us_cfo.filing_link(p.source_id), "https://www.sec.gov/Archives/edgar/data/1/0001265/0001-26-5-index.htm")

    def test_what_is_not_a_free_choice_in_the_market_is_left_out(self):
        for name, text in {
            "sale": form(code="S", acquired="D"), "grant": form(code="A"), "plan": form(plan="true"), "free": form(price="0"),
            "no symbol": form(symbol="NONE LISTED"), "no price": form(price=""), "not a form": "hello",
        }.items():
            with self.subTest(name):
                self.assertEqual(us_cfo.purchases_from_form(text, "2026-12-18", "x"), [])

    def test_each_filing_in_the_window_is_read_once(self):
        sec = Sec({"1": form(), "2": form(symbol="XYZ")})
        filings = us_cfo.read_filings(TODAY, sec)
        self.assertEqual(sorted(p.issuer for p in filings.days["2026-12-18"]), ["ABC", "XYZ"])
        self.assertEqual(list(filings.days), ["2026-12-18"])
        self.assertEqual(len(sec.asked), 4)  # the listing, one day's index and two filings
        self.assertFalse(filings.incomplete)

    def test_a_day_already_read_is_not_read_again(self):
        sec = Sec({"1": form()})
        first = us_cfo.read_filings(TODAY, sec)
        again = Sec({"1": form()})
        self.assertEqual(us_cfo.read_filings(TODAY, again, first.days).days, first.days)
        self.assertEqual(len(again.asked), 1)

    def test_a_missing_filing_is_told_and_many_stop_the_reading(self):
        filings = us_cfo.read_filings(TODAY, Sec({"1": form(), "2": us_cfo.SecError("gone")}))
        self.assertTrue(filings.incomplete)
        with self.assertRaises(us_cfo.SecError):
            us_cfo.read_filings(TODAY, Sec({str(n): us_cfo.SecError("blocked") for n in range(40)}))

    def test_days_already_read_count_when_the_sec_stops(self):
        sec = Sec({"1": form()}, days=("20261217", "20261218"))

        def get(path, *_):
            if path.endswith("form.20261217.idx"):
                raise us_cfo.SecError("blocked")
            return sec(path)

        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, {"SEC_CONTACT": "test", "WEEKLY_CLOSE_STATE_PATH": f"{folder}/seen.json"}
        ), patch.object(us_cfo._Sec, "get", side_effect=get), patch.object(us_cfo, "pick", side_effect=lambda f: f), self.assertLogs(us_cfo.log):
            found = us_cfo.start(TODAY).result(5)
            self.assertEqual((list(found.days), found.incomplete), (["2026-12-18"], True))
            self.assertEqual(list(us_cfo.load_days(us_cfo.state_file())), ["2026-12-18"])

    def test_a_slow_sec_is_waited_for_from_the_start_only(self):
        release = threading.Event()
        self.addCleanup(release.set)
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, {"SEC_CONTACT": "test", "WEEKLY_CLOSE_STATE_PATH": f"{folder}/seen.json"}
        ), patch.object(us_cfo._Sec, "get", side_effect=lambda path: release.wait(10) and "{}"):
            reading = us_cfo.start(TODAY)
            reading._started -= 1200  # the rest of the report took this long
            before = time.monotonic()
            self.assertTrue(reading.result().failed)
            self.assertLess(time.monotonic() - before, 5)

    def test_a_quarter_without_a_folder_yet(self):
        def sec(path):
            if "2027/QTR1" in path:
                raise us_cfo.SecError("404")
            return json.dumps({"directory": {"item": [{"name": "form.20261230.idx"}]}}) if path.endswith("json") else index()

        self.assertEqual(us_cfo.read_filings(date(2027, 1, 3), sec).days, {"2026-12-30": []})

    def test_the_state_file_round_trip(self):
        filings = us_cfo.read_filings(TODAY, Sec({"1": form()}))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "us_filings.json"
            self.assertEqual(us_cfo.load_days(path), {})
            us_cfo.save_days(path, {**filings.days, "2026-11-01": []}, TODAY)
            self.assertEqual(us_cfo.load_days(path), filings.days)
            path.write_text('{"version": 1, "days": {"2026-12-18": [{"odd": 1}]}}', encoding="utf-8")
            self.assertEqual(us_cfo.load_days(path), {})

    def test_off_without_a_contact(self):
        with patch.dict(os.environ, {"SEC_CONTACT": " "}):
            self.assertIsNone(us_cfo.start(TODAY))

    def test_a_silent_sec_is_a_failed_list_not_an_empty_one(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, {"SEC_CONTACT": "test", "WEEKLY_CLOSE_STATE_PATH": f"{folder}/seen.json"}
        ), patch.object(us_cfo._Sec, "get", side_effect=us_cfo.SecError("blocked")), self.assertLogs(us_cfo.log):
            self.assertTrue(us_cfo.start(TODAY).result(5).failed)


class TestPicking(unittest.TestCase):
    def filings(self, *forms):
        return us_cfo.Filings({"2026-12-18": [p for i, f in enumerate(forms) for p in us_cfo.purchases_from_form(f, "2026-12-18", f"edgar/data/1/{i}.txt")]})

    def test_only_cfos_largest_first(self):
        found = us_cfo.cfo_purchases(self.filings(form("AAA"), form("BBB", shares="5000"), form("CCC", title="CEO")))
        self.assertEqual(list(found), ["BBB", "AAA"])

    def test_a_share_issue_to_several_insiders_is_left_out(self):
        same = [form("AAA", person=name, title=title) for name, title in (("A B", "CFO"), ("C D", "CEO"), ("E F", "COO"))]
        self.assertEqual(us_cfo.cfo_purchases(self.filings(*same)), {})

    def test_shares_that_hardly_trade_or_cost_something_else_are_left_out(self):
        purchases = us_cfo.cfo_purchases(self.filings(form("AAA")))["AAA"]
        with patch.object(us_cfo.yahoo, "info", return_value={"longName": "Triple A, Inc.", "industry": "Tools"}):
            for history, shown in ((prices(), True), (prices(volume=10), False), (prices(close=60.0), False), (None, False)):
                with patch.object(us_cfo, "fetch_stock_data", return_value=history):
                    self.assertEqual(us_cfo.describe("AAA", purchases) is not None, shown)

    def test_a_long_list_is_cut_and_failed_lookups_are_told(self):
        filings = self.filings(*(form("A" + chr(65 + i)) for i in range(12)))

        def look_up(symbol, purchases):
            if symbol == "AA":
                raise OSError("down")
            return CfoPurchase(symbol, symbol, "", "2026-12-17", 1.0, 1.0, 1.0, "https://x")

        with self.assertLogs(us_cfo.log):
            found = us_cfo.pick(filings, look_up)
        self.assertEqual((len(found.purchases), found.count, found.incomplete), (8, 11, True))
        with self.assertLogs(us_cfo.log):
            self.assertTrue(us_cfo.pick(self.filings(form()), lambda *_: 1 / 0).failed)


class TestShowing(unittest.TestCase):
    def pages(self, found):
        report = WeeklyReport(generated="2026-12-20 07:00:00", week=51, week_year=2026, prices_as_of="2026-12-18", us_cfo=found)
        return [render_markdown(report), render_html(report), render_web_edition(report)]

    def test_the_list_says_what_it_is_and_what_it_is_not(self):
        line = CfoPurchase("ABC", "A <b> Inc.", "Tools", "2026-12-17", 20_500.0, 20.5, 21.0, "https://www.sec.gov/x")
        for page in self.pages(UsCfoList([line], count=1)):
            self.assertIn("Outside your stocks", page)
            self.assertIn("not tips", page)
            self.assertIn("Almost half did worse", page)
            self.assertIn("20.50 USD", page)
        self.assertNotIn("A <b>", self.pages(UsCfoList([line], count=1))[2])

    def test_failed_empty_and_off(self):
        for page in self.pages(UsCfoList(failed=True)):
            self.assertIn("could not be read this week", page)
        for page in self.pages(UsCfoList()):
            self.assertIn("None found this week", page)
        for page in self.pages(None):
            self.assertNotIn("Outside your stocks", page)


if __name__ == "__main__":
    unittest.main()
