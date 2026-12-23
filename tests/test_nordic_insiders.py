"""Insider purchases from Oslo, Copenhagen and Helsinki, with the exchanges' answers replaced."""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from test_insider_forms import form, pdf

from weekly_close import insider_alert, nordic_insiders
from weekly_close.email_delivery import EmailSettings
from weekly_close.fi_registers import Registers, summary_of
from weekly_close.insider_notices import Notice, only_attached, purchases_from_notice, settle_price
from weekly_close.nordic_insiders import NordicInsiders, exchange_of
from weekly_close.report.insiders import insider_buying
from weekly_close.watchlist import Entry

TODAY = date(2026, 12, 22)
ATTACHMENT = [{"mimetype": "application/pdf", "fileName": "Form.pdf", "attachmentUrl": "https://attachment.example/form"}]
SENTENCE = (
    "Board member Kari Nordmann in Testfjord ASA has on 21 December 2026 bought 2,000 shares in Testfjord ASA "
    "at a price of NOK 105.50 per share. After this Kari Nordmann holds 12,000 shares."
)
FORM = """1
Details of the person discharging managerial responsibilities
a)
Name
Per Test
2
Reason for the notification
a)
Position/status
CFO
b)
Initial notification/Amendment
Initial notification
4
Details of the transaction(s)
a)
Description of the financial instrument, type of instrument
Shares
b)
Nature of the transaction
Purchase
c)
Price(s) and volume(s)
Price: DKK 91,200
Volume: 100 shares
e)
Date of the transaction
2026-12-21"""


def oslo(message_id=1, sign="TEST", published="2026-12-22T15:00:00Z", **more):
    return {"messageId": message_id, "issuerName": "Testfjord ASA", "issuerSign": sign, "publishedTime": published,
            "title": "Mandatory notification of trade", "correctedByMessageId": 0, **more}


def nasdaq(number=7, company="Prøvesmykker A/S", market="Main Market, Copenhagen", language="en", **more):
    return {"disclosureId": number, "company": company, "market": market, "language": language, "languages": ["da", "en"],
            "published": "2026-12-22 10:00:00", "headline": "Transactions", "messageUrl": f"https://view.example/{number}", **more}


class Exchanges:
    """Stands in for both sites' answers."""

    def __init__(self, messages=(), items=(), texts=None):
        self.messages, self.items, self.texts = list(messages), list(items), texts or {}
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        if "newsreader/list" in url:
            return json.dumps({"data": {"messages": self.messages, "overflow": False}}).encode()
        if "query.action" in url:
            first = "NordicMainMarkets" in url
            return json.dumps({"results": {"item": self.items if first else []}}).encode()
        body = self.texts.get(url.rsplit("=", 1)[-1].rsplit("/", 1)[-1])
        if body is None or isinstance(body, bytes):
            return body
        if "newsreader" in url:
            return json.dumps({"data": {"message": {"body": body}}}).encode()
        return f"<html><p>Managers' Transactions</p><p>{body.replace(chr(10), '</p><p>')}</p></html>".encode()


class TestNordicInsiders(unittest.TestCase):
    def source(self, **kwargs):
        exchanges = Exchanges(**kwargs)
        patcher = patch.object(nordic_insiders, "_get", side_effect=exchanges)
        patcher.start()
        self.addCleanup(patcher.stop)
        return exchanges, NordicInsiders(TODAY)

    def test_only_the_three_exchanges_are_covered(self):
        self.assertEqual(exchange_of("PROT.OL").name, "Oslo Børs")
        self.assertEqual(exchange_of("NOVO-B.CO").name, "Nasdaq Copenhagen")
        self.assertIsNone(exchange_of("VOLV-B.ST"))
        self.assertIsNone(exchange_of("AAPL"))

    def test_a_purchase_in_oslo_is_matched_on_the_symbol(self):
        exchanges, source = self.source(messages=[oslo(1), oslo(2, sign="OTHER")], texts={"1": SENTENCE})
        (p,) = source.purchases("TEST.OL", [None])
        self.assertEqual((p.person, p.role, p.shares, p.price, p.currency), ("Kari Nordmann", "Board member", 2000, 105.5, "NOK"))
        self.assertEqual((p.trade_date, p.published, p.source_id), ("2026-12-21", "2026-12-22", "newsweb-1"))
        source.purchases("OTHER2.OL", [None])
        self.assertEqual(sum("list" in url for url in exchanges.asked), 1)  # the list is fetched once

    def test_a_corrected_announcement_is_left_out_and_a_repeated_trade_counts_once(self):
        _, source = self.source(
            messages=[oslo(1), oslo(2), oslo(3, correctedByMessageId=2)], texts={"1": SENTENCE, "2": SENTENCE, "3": SENTENCE}
        )
        self.assertEqual(len(source.purchases("TEST.OL", [None])), 1)

    def test_a_total_in_a_danish_form_becomes_a_price_per_share(self):
        items = [nasdaq(), nasdaq(8, company="Another A/S"), nasdaq(9, language="da"), nasdaq(10, market="Main Market, Helsinki")]
        _, source = self.source(items=items, texts={"7": FORM})
        found = source.purchases("PROEVE.CO", ["Prøvesmykker A/S"])
        self.assertEqual([p.person for p in found], ["Per Test"])
        buying = insider_buying(summary_of(found), TODAY, price=905.0, source="Nasdaq Copenhagen")
        self.assertEqual(buying.purchases[0].value, 91_200)
        self.assertEqual(buying.source, "Nasdaq Copenhagen")

    def test_a_silent_exchange_is_unknown_and_named(self):
        with patch.object(nordic_insiders, "_get", return_value=None):
            source = NordicInsiders(TODAY)
            self.assertIsNone(source.purchases("TEST.OL", ["Testfjord ASA"]))
        self.assertEqual(source.failed, {"Oslo Børs"})

    def test_an_odd_answer_does_not_raise(self):
        for answer in (b"", b"[]", b'{"data": []}', b'{"data": {"messages": [1, {"messageId": null}]}}', b'{"results": {"item": [5]}}'):
            with self.subTest(answer=answer), patch.object(nordic_insiders, "_get", return_value=answer):
                source = NordicInsiders(TODAY)
                source.purchases("TEST.OL", ["Testfjord ASA"])
                source.purchases("PROEVE.CO", ["Prøvesmykker A/S"])

    def test_an_attached_form_is_linked_to_instead_of_passed_over(self):
        _, source = self.source(messages=[oslo(1)], texts={"1": "Please see the attached form."})
        self.assertEqual(source.purchases("TEST.OL", [None]), [])
        self.assertEqual(source.unread["TEST.OL"][0].link, "https://newsweb.oslobors.no/message/1")

    def test_a_form_attached_as_a_pdf_is_read(self):
        attached = pdf(form([("DKK 905.50", "100")], ["100 shares", "DKK 90,550"]))
        items = [nasdaq(attachment=ATTACHMENT)]
        _, source = self.source(items=items, texts={"7": "Please see the attached form.", "form": attached})
        (p,) = source.purchases("PROEVE.CO", ["Prøvesmykker A/S"])
        self.assertEqual((p.person, p.role, p.shares, p.price, p.currency), ("Per Test", "CFO", 100, 905.5, "DKK"))
        self.assertEqual(source.unread, {})

    def test_the_attached_form_goes_before_the_text(self):
        sold = pdf(form([("DKK 905.50", "100")], ["100 shares", "DKK 90,550"], nature="Sale of shares"))
        items = [nasdaq(attachment=ATTACHMENT)]
        _, source = self.source(items=items, texts={"7": FORM, "form": sold})
        self.assertEqual(source.purchases("PROEVE.CO", ["Prøvesmykker A/S"]), [])

    def test_a_pdf_without_text_is_linked_to(self):
        items = [nasdaq(attachment=ATTACHMENT)]
        _, source = self.source(items=items, texts={"7": "Please see the attached form.", "form": pdf([])})
        self.assertEqual(source.purchases("PROEVE.CO", ["Prøvesmykker A/S"]), [])
        self.assertEqual([item.id for item in source.unread["PROEVE.CO"]], ["nasdaq-7"])

    def test_a_pdf_that_does_not_load_is_unknown(self):
        _, source = self.source(items=[nasdaq(attachment=ATTACHMENT)], texts={"7": "Please see the attached form."})
        self.assertIsNone(source.purchases("PROEVE.CO", ["Prøvesmykker A/S"]))
        self.assertEqual(source.failed, {"Nasdaq Copenhagen"})

    def test_registers_ask_the_exchange_for_its_own_stocks_only(self):
        _, source = self.source(messages=[oslo(1)], texts={"1": SENTENCE})
        registers = Registers(today=TODAY, purchases=[], abroad=source)
        self.assertEqual(registers.insiders("Testfjord ASA", "TEST.OL").people, 1)
        self.assertIsNone(registers.insiders("Testfjord ASA", "TEST.ST"))


class TestNotices(unittest.TestCase):
    def read(self, text, language="en", currency="NOK"):
        return purchases_from_notice(Notice("Testfjord ASA", "2026-12-22", "Trade", text, language, currency))

    def test_norwegian_sentence(self):
        (p,) = self.read(
            "Finansdirektør Ola Hansen har den 21. desember 2026 kjøpt 1.500 aksjer i Testfjord ASA til kurs NOK 12,40 per aksje.", "no"
        )
        self.assertEqual((p.person, p.role, p.shares, p.price), ("Ola Hansen", "CFO", 1500, 12.4))

    def test_what_is_not_the_insiders_own_purchase_is_left_out(self):
        for text in (
            "CEO Ola Hansen has sold 1,500 shares in Testfjord ASA at a price of NOK 12.40 per share.",
            "CEO Ola Hansen has acquired 1,500 shares in Testfjord ASA at NOK 12.40 per share through exercise of options.",
            "The board member Kari Nordmann was allocated 1,500 shares at NOK 12.40 per share in the private placement.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.read(text), [])

    def test_a_vice_chair_is_not_the_chair(self):
        (p,) = self.read(
            "AWC AS, a related party to vice chairman in Testfjord ASA Arve Berg, has today 11 December 2026 acquired "
            "88,000 shares in Testfjord ASA at a price of NOK 522.0953 per share."
        )
        self.assertEqual((p.role, p.related, p.shares), ("Vice chair", True, 88_000))

    def test_only_attached(self):
        self.assertTrue(only_attached("Please find attached the notification."))
        self.assertFalse(only_attached("Kari Nordmann sold 2,000 shares. See the attached form."))

    def test_a_price_that_fits_the_market_is_kept(self):
        (p,) = self.read(SENTENCE)
        self.assertEqual(settle_price(p, 104.0), p)
        self.assertEqual(settle_price(p, None), p)


class TestAlertAbroad(unittest.TestCase):
    INFO = {"TEST.OL": {"longName": "Testfjord ASA", "currentPrice": 106.0, "currency": "NOK"}}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sent = []
        for item in (
            patch.dict(os.environ, {"WEEKLY_CLOSE_STATE_PATH": str(Path(folder.name) / "seen_news.json")}),
            patch.object(insider_alert, "load_watchlist", return_value=[Entry("TEST.OL", "Testfjord")]),
            patch.object(insider_alert, "fetch_insider_purchases", return_value=[]),
            patch("weekly_close.yahoo.info", side_effect=lambda ticker: self.INFO.get(ticker, {})),
            patch("weekly_close.yahoo.chart_info", return_value={}),
        ):
            item.start()
            self.addCleanup(item.stop)

    def run_alert(self, exchanges, day=TODAY):
        settings = EmailSettings(user="me@example.com", password="x", recipients=("me@example.com",))
        with patch.object(nordic_insiders, "_get", side_effect=exchanges):
            return insider_alert.run(day, settings, send=lambda message, settings: self.sent.append(message))

    def test_a_purchase_is_emailed_once_with_its_source(self):
        exchanges = Exchanges(messages=[oslo(1)], texts={"1": SENTENCE})
        self.assertEqual(self.run_alert(exchanges), 1)
        text = self.sent[0].get_body(("plain",)).get_content()
        self.assertIn("Kari Nordmann (Board member), 2,000 shares for 211.0K NOK", text)
        self.assertIn("Source: Oslo Børs.", text)
        self.assertEqual(self.run_alert(exchanges, date(2026, 12, 23)), 0)

    def test_the_first_run_abroad_skips_old_purchases(self):
        old = Exchanges(messages=[oslo(1, published="2026-12-10T10:00:00Z")], texts={"1": SENTENCE})
        self.assertEqual(self.run_alert(old), 0)

    def test_an_announcement_that_cant_be_read_is_linked_to_once(self):
        exchanges = Exchanges(messages=[oslo(1)], texts={"1": "Please see the attached form."})
        self.assertEqual(self.run_alert(exchanges), 1)
        self.assertEqual(self.sent[0]["Subject"], "Insider announcement to read: Testfjord")
        for kind in ("plain", "html"):
            self.assertIn("https://newsweb.oslobors.no/message/1", self.sent[0].get_body((kind,)).get_content())
        self.assertNotIn("bought shares", self.sent[0].get_body(("plain",)).get_content())
        self.assertEqual(self.run_alert(exchanges, date(2026, 12, 23)), 0)

    def test_a_sale_is_not_linked_to(self):
        exchanges = Exchanges(messages=[oslo(1)], texts={"1": "Per Test has sold shares. Please see the attached form."})
        self.assertEqual(self.run_alert(exchanges), 0)

    def test_a_text_that_does_not_load_is_tried_again(self):
        self.assertEqual(self.run_alert(Exchanges(messages=[oslo(1)])), 0)
        self.assertEqual(self.run_alert(Exchanges(messages=[oslo(1)], texts={"1": SENTENCE}), date(2026, 12, 23)), 1)

    def test_the_state_does_not_tell_which_stock(self):
        messages = [oslo(1), oslo(2, sign="OTHER"), oslo(3, sign="THIRD")]
        self.run_alert(Exchanges(messages=messages, items=[nasdaq()], texts={"1": SENTENCE}))
        state = json.loads(insider_alert.alert_state_path().read_text(encoding="utf-8"))
        self.assertEqual(set(state["seen"]), {"newsweb-1", "newsweb-2", "newsweb-3", "nasdaq-7"})


if __name__ == "__main__":
    unittest.main()
