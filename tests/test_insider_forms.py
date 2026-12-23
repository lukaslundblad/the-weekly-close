"""The EU form in PDFs, drawn here the ways companies lay it out."""
import io
import unittest

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from weekly_close.insider_forms import read_forms
from weekly_close.insider_notices import FormTrade, Notice, purchases_from_forms

NOTICE = Notice("Prøvesmykker A/S", "2026-12-22", "Transactions", "", "en", "DKK")


def pdf(*pages):
    """A PDF with one page per list of ``(text, x, y)``, in points from the top left of an A4 page."""
    target = io.BytesIO()
    with PdfPages(target) as document:
        for page in pages:
            figure = Figure(figsize=(595 / 72, 842 / 72))
            for text, x, y in page:
                figure.text(x / 595, 1 - y / 842, text, fontsize=9, va="top")
            document.savefig(figure)
    return target.getvalue()


def form(prices, total, person="Per Test", position="CFO", nature="Purchase of shares", instrument="Shares", date="2026-12-21"):
    """The usual layout: names on the left, answers on the right, a small table for the prices."""
    page = [
        ("1.", 34, 60), ("Details of the person discharging managerial responsibilities/person closely associated", 78, 60),
        ("a)", 34, 80), ("Name", 78, 80), (person, 210, 78),
        ("2.", 34, 100), ("Reason for the notification", 78, 100),
        ("a)", 34, 120), ("Position/status", 78, 120), (position, 210, 118),
        ("Initial notification/Amend-", 78, 140), ("ment", 78, 152), ("Initial notification", 210, 138),
        ("Details of the issuer, emission allowance market participant, auction platform", 78, 170),
        ("Name", 78, 190), ("Prøvesmykker A/S", 210, 188),
        ("Details of the transaction(s): section to be repeated for each type of instrument", 78, 210),
        ("Description of the financial", 78, 230), ("instrument, type of instru-", 78, 242), (instrument, 210, 228),
        ("Nature of the transaction", 78, 270), (nature, 210, 268),
        ("Price(s) and volume(s)", 78, 292), ("Price(s)", 280, 294), ("Volume(s)", 448, 294),
    ]
    for index, (price, volume) in enumerate(prices):
        page += [(price, 270, 310 + index * 14), (volume, 460, 310 + index * 14)]
    page += [("Aggregated information", 78, 400), ("- Aggregated volume", 78, 415), ("- Price", 78, 430)]
    page += [(text, 210, 413 + index * 15) for index, text in enumerate(total)]
    return [*page, ("Date of the transaction", 78, 460), (date, 210, 458), ("Place of the transaction", 78, 480), ("XCSE", 210, 478)]


class TestForms(unittest.TestCase):
    def one(self, *pages) -> FormTrade:
        (trade,) = read_forms(pdf(*pages))
        return trade

    def lot(self, *args, **kwargs):
        trade = self.one(form(*args, **kwargs))
        return trade.shares, trade.price and round(trade.price, 4)

    def test_the_answers_are_read_from_the_column_beside_the_names(self):
        trade = self.one(form([("DKK 8.64", "36,057")], ["Aggregated volume: 36,057", "Total price: DKK 311,532.48"]))
        self.assertEqual(
            (trade.person, trade.position, trade.instrument, trade.nature, trade.currency, trade.day),
            ("Per Test", "CFO", "Shares", "Purchase of shares", "DKK", "2026-12-21"),
        )
        self.assertEqual((trade.shares, trade.price), (36_057, 8.64))

    def test_prices_are_weighted_and_agree_with_the_total(self):
        self.assertEqual(self.lot([("DKK 10", "100"), ("DKK 20", "300")], ["400 shares", "DKK 7,000"]), (400, 17.5))

    def test_danish_numbers(self):
        self.assertEqual(self.lot([("DKK 0,81", "351.390")], ["351.390 stk.", "DKK 284.625,90"]), (351_390, 0.81))
        self.assertEqual(self.lot([("1.091,50", "142")], ["142", "1.091,50 DKK"]), (142, 1091.5))

    def test_amounts_paid_in_the_place_of_the_prices(self):
        self.assertEqual(self.lot([("198.900", "221")], ["1.141 stk.", "1.026.900 kr."]), (1141, 900))

    def test_a_form_that_contradicts_itself_is_not_read(self):
        self.assertEqual(self.lot([("DKK 8.64", "36,057")], ["12,000 shares", "DKK 99.00"]), (None, None))
        self.assertEqual(self.lot([("DKK 8.64", "")], []), (None, None))

    def test_the_authoritys_own_layout_has_the_answers_below(self):
        trade = self.one([
            ("1. Nærmere oplysninger om personen med ledelsesansvar", 43, 60), ("a) Navn", 43, 75), ("Per Test", 47, 92),
            ("2. Årsag til indberetningen", 43, 110), ("a) Stilling/titel", 43, 125), ("b) Første indberetning/ændring", 300, 125),
            ("Administrerende direktør", 47, 142), ("Første indberetning", 303, 142),
            ("4. Nærmere oplysninger om transaktionen", 43, 200),
            ("a) Beskrivelse af det finansielle", 43, 220), ("b) Transaktionens art", 300, 220),
            ("Aktie", 47, 238), ("køb", 303, 238),
            ("c) Pris(er)", 43, 270), ("c) Mængde(r)", 300, 270), ("675", 47, 290), ("71", 303, 290), ("670", 47, 318), ("162", 303, 318),
            ("d) Aggregerede oplysninger - Aggregeret mængde - Pris", 43, 350), ("233 stk.", 49, 368), ("156.465 DKK", 49, 380),
            ("e) Dato for transaktionen", 43, 410), ("f) Sted for transaktionen", 300, 410), ("03-12-2026", 47, 428), ("XCSE", 303, 428),
        ])
        self.assertEqual((trade.person, trade.nature, trade.shares, trade.day), ("Per Test", "køb", 233, "2026-12-03"))
        self.assertAlmostEqual(trade.price, 671.524, places=3)

    def test_several_forms_in_one_file(self):
        first = form([("DKK 10", "100")], ["100", "DKK 1,000"])
        second = form([("DKK 11", "200")], ["200", "DKK 2,200"], person="Kari Prøve")
        self.assertEqual([(t.person, t.shares) for t in read_forms(pdf(first, second))], [("Per Test", 100), ("Kari Prøve", 200)])

    def test_files_that_are_no_form(self):
        for data in (b"", b"<html></html>", b"%PDF-1.4 damaged", pdf([("Kind regards", 78, 80)])):
            with self.subTest(data=data[:12]), self.assertNoLogs("weekly_close", "ERROR"):
                self.assertEqual(read_forms(data), [])


class TestPurchases(unittest.TestCase):
    def trade(self, **changes) -> FormTrade:
        values = {"person": "Per Test", "position": "CFO", "instrument": "Shares", "nature": "Purchase", "shares": 100.0,
                  "price": 10.0, "currency": "DKK", "day": "2026-12-21"}
        return FormTrade(**{**values, **changes})

    def read(self, *trades):
        return purchases_from_forms(NOTICE, list(trades))

    def test_a_purchase(self):
        (p,), missed = self.read(self.trade(person="PER TEST"))
        self.assertFalse(missed)
        self.assertEqual((p.person, p.role, p.related, p.shares, p.price, p.trade_date), ("Per Test", "CFO", False, 100, 10, "2026-12-21"))

    def test_an_insiders_own_company_is_related(self):
        (p,), _ = self.read(self.trade(person="Prøve Holding ApS ejet af direktør Per Test"))
        self.assertEqual((p.person, p.related), ("Prøve Holding ApS", True))

    def test_other_trades_are_left_out_but_understood(self):
        for changes in (
            {"nature": "Sale of shares"}, {"nature": "Gross pay scheme"}, {"nature": "Subscription of shares (exercise of warrants)"},
            {"nature": "Køb som led i en løbende medarbejderaktieordning"}, {"nature": "Acquisition of shares by way of inheritance"},
            {"instrument": "Share options"}, {"price": 0.0}, {"nature": "Sale", "shares": None, "price": None},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.read(self.trade(**changes)), ([], False))

    def test_shares_moved_between_an_insiders_companies_are_no_purchase(self):
        self.assertEqual(self.read(self.trade(person="Test ApS"), self.trade(nature="Sale")), ([], False))

    def test_what_could_not_be_read_is_told(self):
        for changes in ({"shares": None, "price": None}, {"nature": ""}, {"nature": "b)"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.read(self.trade(**changes)), ([], True))
        self.assertEqual(self.read(), ([], True))


if __name__ == "__main__":
    unittest.main()
