"""The daily insider alert, with the register, Yahoo and the mail server replaced."""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from weekly_close import insider_alert
from weekly_close.email_delivery import EmailSendError, EmailSettings
from weekly_close.fi_registers import Purchase
from weekly_close.watchlist import Entry

TODAY = date(2026, 12, 22)
SETTINGS = EmailSettings(user="me@example.com", password="x", recipients=("me@example.com",))
INFO = {
    "SWEC-B.ST": {"longName": "Sweco AB (publ)", "currentPrice": 100.0, "fiftyTwoWeekHigh": 160.0,
                  "averageVolume": 400_000, "currency": "SEK"},
    "VOLV-B.ST": {"longName": "AB Volvo (publ)", "currentPrice": 280.0, "fiftyTwoWeekHigh": 285.0,
                  "averageVolume": 4_000_000, "currency": "SEK"},
}
WATCHLIST = [Entry("SWEC-B.ST", "Sweco"), Entry("VOLV-B.ST", "Volvo")]


def bought(person, role="CFO", issuer="Sweco AB (publ)", published="2026-12-22", trade="2026-12-21", shares=10_000):
    return Purchase(issuer, person, role, published, trade, shares, 101.0, "SEK")


CLUSTER = [bought("Åsa <Berg>"), bought("Jonas Ek", "CEO", published="2026-12-18", trade="2026-12-17")]


class TestInsiderAlert(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.sent = []
        for item in (
            patch.dict(os.environ, {"WEEKLY_CLOSE_STATE_PATH": str(self.folder / "seen_news.json")}),
            patch.object(insider_alert, "OUTPUT_DIR", self.folder),
            patch.object(insider_alert, "load_watchlist", return_value=WATCHLIST),
            patch("weekly_close.yahoo.info", side_effect=lambda ticker: INFO.get(ticker, {})),
            patch("weekly_close.yahoo.chart_info", return_value={}),
        ):
            item.start()
            self.addCleanup(item.stop)

    def run_alert(self, purchases, today=TODAY, **kwargs):
        kwargs.setdefault("send", lambda message, settings: self.sent.append(message))
        with patch.object(insider_alert, "fetch_insider_purchases", return_value=purchases):
            return insider_alert.run(today, SETTINGS, **kwargs)

    def test_a_new_cluster_is_emailed_once(self):
        self.assertEqual(self.run_alert(CLUSTER), 1)
        message = self.sent[0]
        self.assertEqual(message["Subject"], "Insiders bought shares: Sweco")
        text = message.get_body(("plain",)).get_content()
        self.assertIn("2 insiders, including the CFO, bought shares for 2.0M SEK", text)
        self.assertIn("38% below its 52-week high", text)
        html = message.get_body(("html",)).get_content()
        self.assertIn("Åsa &lt;Berg&gt;", html)
        self.assertEqual(self.run_alert(CLUSTER, today=date(2026, 12, 23)), 0)
        self.assertEqual(len(self.sent), 1)

    def test_a_later_buyer_is_new_even_when_a_run_was_missed(self):
        self.run_alert(CLUSTER)
        more = [bought("Eva Lind", "Chair", published="2026-12-23", trade="2026-12-22"), *CLUSTER]
        self.assertEqual(self.run_alert(more, today=date(2026, 12, 28)), 1)

    def test_a_correction_is_not_a_new_purchase(self):
        self.run_alert(CLUSTER)
        corrected = [bought("Åsa <Berg>", published="2026-12-23", shares=10_500), CLUSTER[1]]
        self.assertEqual(self.run_alert(corrected, today=date(2026, 12, 23)), 0)

    def test_one_larger_purchase_is_enough(self):
        self.assertEqual(self.run_alert([bought("Per Ås", "Board member", shares=1_000)]), 1)
        self.assertIn("1 insider bought shares for 101.0K SEK", self.sent[0].get_body(("plain",)).get_content())

    def test_quiet_days_send_nothing(self):
        self.assertEqual(self.run_alert([]), 0)
        self.assertEqual(self.run_alert([bought("X", issuer="Another AB")]), 0)
        small = bought("Per Ås", "Board member", issuer="AB Volvo", shares=100)
        self.assertEqual(self.run_alert([small]), 0)
        self.assertEqual(self.sent, [])

    def test_the_first_run_does_not_report_old_purchases(self):
        old = [bought("Åsa Berg", published="2026-12-10"), bought("Jonas Ek", "CEO", published="2026-12-11")]
        self.assertEqual(self.run_alert(old), 0)

    def test_a_failed_email_is_tried_again(self):
        def fail(message, settings):
            raise EmailSendError("connecting", OSError("down"))

        with self.assertRaises(EmailSendError):
            self.run_alert(CLUSTER, send=fail)
        self.assertEqual(self.run_alert(CLUSTER), 1)

    def test_dry_run_writes_the_email_and_remembers_nothing(self):
        with patch("builtins.print"):
            self.assertEqual(self.run_alert(CLUSTER, dry_run=True), 1)
        self.assertTrue((self.folder / "insider_alert.eml").is_file())
        self.assertFalse(insider_alert.alert_state_path().exists())
        self.assertEqual(self.sent, [])

    def test_the_state_names_nobody(self):
        self.run_alert(CLUSTER)
        text = insider_alert.alert_state_path().read_text(encoding="utf-8")
        self.assertNotIn("sweco", text.casefold())
        self.assertEqual(len(json.loads(text)["seen"]), 2)

    def test_a_damaged_state_counts_as_a_first_run(self):
        insider_alert.alert_state_path().write_text("[1, 2", encoding="utf-8")
        self.assertEqual(self.run_alert(CLUSTER), 1)

    def test_failures_are_not_quiet_days(self):
        with self.assertRaisesRegex(insider_alert.AlertError, "did not answer"):
            self.run_alert(None)
        nameless = [Entry("SWEC-B.ST"), Entry("VOLV-B.ST")]
        with patch.object(insider_alert, "load_watchlist", return_value=nameless), \
                patch("weekly_close.yahoo.info", return_value={}), \
                self.assertRaisesRegex(insider_alert.AlertError, "no company names"):
            self.run_alert(CLUSTER)

    def test_yahoo_down_falls_back_to_the_watchlist_name(self):
        with patch("weekly_close.yahoo.info", return_value={}):
            self.assertEqual(self.run_alert(CLUSTER), 1)
        self.assertNotIn("The price", self.sent[0].get_body(("plain",)).get_content())

    def test_a_stock_without_a_name_is_checked_on_the_next_run(self):
        volvo = bought("Per Ås", "CEO", issuer="AB Volvo")
        nameless = [Entry("SWEC-B.ST"), Entry("VOLV-B.ST")]
        only_volvo = {"VOLV-B.ST": INFO["VOLV-B.ST"]}
        self.run_alert([])  # not a first run
        with patch.object(insider_alert, "load_watchlist", return_value=nameless):
            with patch("weekly_close.yahoo.info", side_effect=lambda t: only_volvo.get(t, {})), \
                    self.assertLogs(insider_alert.log, "WARNING"):
                self.assertEqual(self.run_alert([*CLUSTER, volvo]), 1)
                # Still no name the next evening: nothing is sent twice and nothing is lost.
                self.assertEqual(self.run_alert([*CLUSTER, volvo], today=date(2026, 12, 23)), 0)
            state = insider_alert.alert_state_path().read_text(encoding="utf-8")
            self.assertEqual(self.run_alert([*CLUSTER, volvo], today=date(2026, 12, 23)), 1)
            self.assertEqual(self.run_alert([*CLUSTER, volvo], today=date(2026, 12, 23)), 0)
        self.assertEqual([m["Subject"] for m in self.sent],
                         ["Insiders bought shares: AB Volvo (publ)", "Insiders bought shares: Sweco AB (publ)"])
        # Every new purchase is listed as unchecked, not only the nameless stock's.
        self.assertEqual(len(json.loads(state)["unchecked"]["0"]), 3)
        self.assertNotIn("SWEC", state)

    def test_the_price_chart_gives_the_name_when_company_info_does_not(self):
        chart = {"longName": "Sweco AB (publ)", "regularMarketPrice": 100.0, "fiftyTwoWeekHigh": 160.0}
        with patch.object(insider_alert, "load_watchlist", return_value=[Entry("SWEC-B.ST")]), \
                patch("weekly_close.yahoo.info", return_value={}), \
                patch("weekly_close.yahoo.chart_info", return_value=chart):
            self.assertEqual(self.run_alert(CLUSTER), 1)
        self.assertIn("38% below its 52-week high", self.sent[0].get_body(("plain",)).get_content())

    def test_a_state_from_before_unchecked_stocks_still_counts(self):
        path = insider_alert.alert_state_path()
        seen = {insider_alert.purchase_id(p): p.published for p in CLUSTER}
        path.write_text(json.dumps({"version": 1, "seen": seen}), encoding="utf-8")
        self.assertEqual(self.run_alert(CLUSTER), 0)


if __name__ == "__main__":
    unittest.main()
