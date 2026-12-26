"""Similar companies: who they are, which numbers count, and the sentence about the price."""
import tomllib
import unittest
from importlib import resources
from unittest.mock import patch

from weekly_close import peers
from weekly_close.report.model import PeerCompany, PeerComparison
from weekly_close.report.peers import business_line, columns, price_line
from weekly_close.watchlist import format_watchlist, parse_watchlist


def info(name="ABC AB", currency="SEK", accounts="SEK", cap=1e10, **numbers):
    return {"longName": name, "currency": currency, "financialCurrency": accounts, "marketCap": cap,
            "trailingPE": 20.0, "enterpriseToEbitda": 10.0, "priceToBook": 2.0, "industry": "Tools", **numbers}


def comparison(own, others, kind=""):
    return PeerComparison(own, [PeerCompany(f"P{n}", f"Peer {n}", *values) for n, values in enumerate(others)], "tools", kind)


class CompanyTests(unittest.TestCase):
    def test_a_ratio_across_currencies_is_left_out(self):
        self.assertIsNone(peers.company_from("X", info(accounts="EUR")).ev_to_ebitda)
        self.assertIsNone(peers.company_from("X", info(accounts="EUR")).price_to_book)
        self.assertEqual(peers.company_from("X", info(accounts="EUR")).pe_ratio, 20.0)
        self.assertEqual(peers.company_from("X", info(currency="GBp", accounts="GBP")).ev_to_ebitda, 10.0)

    def test_losses_and_near_zero_profit_give_no_ratio(self):
        company = peers.company_from("X", info(trailingPE=1291.8, enterpriseToEbitda=-4, operatingMargins="Infinity"))
        self.assertEqual((company.pe_ratio, company.ev_to_ebitda, company.operating_margin), (None, None, None))
        self.assertIsNone(peers.company_from("X", {"longName": "Nothing known"}))

    def test_industry_peers_are_the_closest_in_size_once_each(self):
        quotes = [
            {"symbol": "ABC-B.ST", "longName": "ABC AB (publ)", "currency": "SEK", "marketCap": 1e10},
            {"symbol": "NEAR-A.ST", "longName": "Near AB", "currency": "SEK", "marketCap": 2e10},
            {"symbol": "NEAR-B.ST", "longName": "Near AB", "currency": "SEK", "marketCap": 1.2e10},
            {"symbol": "EUR.HE", "longName": "Euro Oyj", "currency": "EUR", "marketCap": 1.5e9},
            {"symbol": "GIANT.CO", "longName": "Giant A/S", "currency": "DKK", "marketCap": 1e13},
            {"symbol": "NOSIZE.OL", "longName": "No Size ASA", "currency": "NOK"},
        ]
        self.assertEqual(peers.industry_peers(info(), quotes), ["NEAR-B.ST", "EUR.HE"])


class FetchTests(unittest.TestCase):
    def _fetch(self, ticker, infos, chosen=(), **screen):
        with (
            patch("weekly_close.peers.yahoo.info", side_effect=lambda t: infos.get(t, {})),
            patch("weekly_close.peers.yf.screen", **screen) as asked,
        ):
            return peers.fetch_peers(ticker, chosen), asked

    def test_the_watchlists_own_peers_come_first(self):
        infos = {t: info(name=t) for t in ("EPI-B.ST", "A.ST", "B.ST", "C.ST")}
        found, asked = self._fetch("EPI-B.ST", infos, ("A.ST", "b.st", "C.ST", "EPI-B.ST", "GONE.ST"))
        self.assertEqual([c.ticker for c in found.companies], ["A.ST", "B.ST", "C.ST"])
        self.assertEqual(found.basis, "your own choice")
        asked.assert_not_called()

    def test_a_picked_list_needs_no_search(self):
        infos = {t: info(name=t) for t in ("EPI-B.ST", "SAND.ST", "METSO.HE", "CAT")}
        found, asked = self._fetch("EPI-B.ST", infos)
        self.assertEqual((len(found.companies), found.basis), (3, "mining and construction equipment"))
        asked.assert_not_called()

    def test_others_are_found_by_industry(self):
        names = ("A", "B", "C")
        quotes = [{"symbol": f"{n}.ST", "longName": f"{n} AB", "currency": "SEK", "marketCap": 1e10} for n in names]
        infos = {"TOOL.ST": info(), **{f"{n}.ST": info(name=n) for n in names}}
        with patch("weekly_close.peers.yf.EquityQuery"):
            found, _ = self._fetch("TOOL.ST", infos, return_value={"quotes": quotes})
            few, _ = self._fetch("TOOL.ST", infos, return_value={"quotes": quotes[:2]})
        self.assertEqual((len(found.companies), found.basis), (3, "Nordic companies in Tools"))
        self.assertIsNone(few)

    def test_the_search_accepts_industries_with_a_dash(self):
        for industry in ("Banks - Regional", "Drug Manufacturers - General", "Real Estate - Diversified"):
            with self.subTest(industry=industry), self.assertNoLogs("weekly_close.peers", "WARNING"):
                _, asked = self._fetch("BIG.ST", {"BIG.ST": {**info(), "industry": industry}}, return_value={"quotes": []})
                asked.assert_called_once()

    def test_a_failure_leaves_the_section_out(self):
        with patch("weekly_close.peers.yf.EquityQuery"), self.assertLogs("weekly_close.peers", "WARNING"):
            found, _ = self._fetch("TOOL.ST", {"TOOL.ST": info()}, side_effect=RuntimeError("down"))
        self.assertIsNone(found)

    def test_every_picked_list_is_usable(self):
        stocks = tomllib.loads(resources.files("weekly_close").joinpath("peers.toml").read_text("utf-8"))["stock"]
        for stock in stocks:
            with self.subTest(stock=stock["name"]):
                self.assertTrue(peers.MIN_PEERS <= len(set(stock["peers"])) <= peers.MAX_PEERS)
                self.assertFalse(set(stock["tickers"]) & set(stock["peers"]))


class WordsTests(unittest.TestCase):
    OTHERS = [(20.0, 10.0, 1.0, 0.10, 0.05), (22.0, 11.0, 2.0, 0.12, 0.06), (24.0, 12.0, 3.0, 0.14, 0.07)]

    def test_the_price_line(self):
        for pe, ev, start in (
            (18.0, 9.0, "Priced lower than similar companies: P/E 18.0 against 22.0"),
            (22.5, 11.2, "Priced about the same as similar companies: "),
            (30.0, 8.0, "Against similar companies: higher on P/E (30.0 against 22.0), lower on EV/EBITDA (8.0 "),
            (30.0, 11.0, "Against similar companies: higher on P/E (30.0 against 22.0), about the same on EV/EBITDA "),
        ):
            with self.subTest(pe=pe, ev=ev):
                self.assertTrue(price_line(comparison(PeerCompany("X", "X", pe, ev), self.OTHERS)).startswith(start))
        line = price_line(comparison(PeerCompany("X", "X", 26.0, 14.0), self.OTHERS))
        self.assertEqual(line, "Priced higher than similar companies: P/E 26.0 against 22.0, EV/EBITDA 14.0 against 11.0.")

    def test_the_short_form_for_the_card(self):
        self.assertEqual(price_line(comparison(PeerCompany("X", "X", 26.0, 14.0), self.OTHERS), short=True),
                         "Priced higher: P/E 26.0 against 22.0, EV/EBITDA 14.0 against 11.0.")
        self.assertTrue(price_line(comparison(PeerCompany("X", "X", 30.0, 8.0), self.OTHERS), short=True)
                        .startswith("Higher on P/E (30.0 against 22.0), lower on EV/EBITDA"))

    def test_the_business_line(self):
        own = PeerCompany("X", "X", 26.0, 14.0, operating_margin=0.21, sales_growth=0.1)
        self.assertEqual(business_line(comparison(own, self.OTHERS)),
                         "Operating margin 21.0% against 12.0%, sales growth 10.0% against 6.0%.")

    def test_an_investment_company_is_compared_on_book_value(self):
        found = comparison(PeerCompany("X", "X", 6.0, None, 1.0, 0.8), self.OTHERS, "investment")
        self.assertEqual([c.label for c in columns(found)], ["Price to book"])
        self.assertEqual(price_line(found), "Priced lower than similar companies: price to book 1.00 against 2.00.")

    def test_too_few_numbers_give_no_line(self):
        own = PeerCompany("X", "X", None, 14.0)
        self.assertEqual(price_line(comparison(own, [(20.0, None), (21.0, 9.0), (22.0, 9.0)])), "")


class WatchlistTests(unittest.TestCase):
    def test_peers_are_read_and_written(self):
        text = "EPI-B.ST Epiroc AB | thesis: mining; peers: sand.st, METSO.HE ,\n"
        entry = parse_watchlist(text)[0]
        self.assertEqual((entry.thesis, entry.peers), ("mining", ("SAND.ST", "METSO.HE")))
        self.assertEqual(parse_watchlist(format_watchlist([entry])), [entry])


if __name__ == "__main__":
    unittest.main()
