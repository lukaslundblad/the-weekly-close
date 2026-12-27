import gzip
import io
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from weekly_close.fi_registers import (
    _get,
    INSIDER_EXPORT_CAP,
    Purchase,
    Registers,
    ShortHistory,
    ShortPosition,
    decode_export,
    drop_joint_purchases,
    english_role,
    fetch_insider_purchases,
    fetch_short_positions,
    issuer_key,
    load_registers,
    load_short_history,
    merge_same_day,
    parse_insider_export,
    parse_short_aggregate,
    person_key,
    purchase_from_row,
    read_ods_rows,
    read_spreadsheet_rows,
    aggregate_links,
    html_table_rows,
    SHORT_AGGREGATE_URLS,
    SHORT_REGISTER_PAGES,
    save_short_history,
    summarize_purchases,
)
from weekly_close.report.summary import cluster_buy_line

HEADER = [
    "Publiceringsdatum", "Emittent", "LEI-kod", "Anmälningsskyldig", "Person i ledande ställning",
    "Befattning", "Närstående", "Korrigering", "Beskrivning av korrigering", "Är förstagångsrapportering",
    "Är kopplad till aktieprogram", "Karaktär", "Instrumenttyp", "Instrumentnamn", "ISIN",
    "Transaktionsdatum", "Volym", "Volymsenhet", "Pris", "Valuta", "Handelsplats", "Status",
]


def export_row(**changes) -> list[str]:
    row = {
        "Publiceringsdatum": "2026-12-03 08:15:00", "Emittent": "Sweco AB (publ)", "LEI-kod": "LEI1",
        "Anmälningsskyldig": "Åsa Bergman", "Person i ledande ställning": "Åsa Bergman",
        "Befattning": "Verkställande direktör (VD)", "Närstående": "", "Korrigering": "",
        "Beskrivning av korrigering": "", "Är förstagångsrapportering": "", "Är kopplad till aktieprogram": "Nej",
        "Karaktär": "Förvärv", "Instrumenttyp": "Aktie", "Instrumentnamn": "Sweco B", "ISIN": "SE0014960373",
        "Transaktionsdatum": "2026-12-02 00:00:00", "Volym": "5 000", "Volymsenhet": "Antal",
        "Pris": "152,40", "Valuta": "SEK", "Handelsplats": "XSTO", "Status": "Aktuell",
    }
    row.update(changes)
    return [row[name] for name in HEADER]


def export_bytes(rows: list[list[str]]) -> bytes:
    """FI's format: UTF-16 with a BOM, semicolons, a trailing empty column."""
    lines = [";".join(HEADER) + ";"] + [";".join(row) + ";" for row in rows]
    return ("\r\n".join(lines) + "\r\n").encode("utf-16")


class TestNames(unittest.TestCase):
    def test_issuer_key_matches_yahoo_and_fi_spellings(self):
        self.assertEqual(issuer_key("AB Volvo (publ)"), "volvo")
        self.assertEqual(issuer_key("AB VOLVO"), "volvo")
        self.assertEqual(issuer_key("Volvo Car AB ser. B"), "volvo car")
        self.assertEqual(issuer_key("Sweco AB (publ)"), issuer_key("Sweco AB"))
        self.assertNotEqual(issuer_key("Volvo Car AB"), issuer_key("AB Volvo"))
        self.assertIsNone(issuer_key(None))
        self.assertIsNone(issuer_key("AB (publ)"))

    def test_english_role(self):
        self.assertEqual(english_role("Verkställande direktör (VD)"), "CEO")
        self.assertEqual(english_role("Vice VD"), "Deputy CEO")
        self.assertEqual(english_role("Styrelseordförande"), "Chair")
        self.assertEqual(english_role("Styrelseledamot/suppleant"), "Board member")
        self.assertEqual(english_role("Ekonomichef/finanschef/finansdirektör"), "CFO")
        self.assertEqual(
            english_role("Arbetstagarrepresentant i styrelsen eller arbetstagarsuppleant"), "Employee representative"
        )
        self.assertEqual(english_role("Head of Investor Relations"), "Head of Investor Relations")
        self.assertEqual(english_role(""), "")


class TestInsiderExport(unittest.TestCase):
    def test_reads_fis_utf16_semicolon_export(self):
        rows = parse_insider_export(decode_export(export_bytes([export_row()])))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Emittent"], "Sweco AB (publ)")

    def test_no_break_spaces_from_fi_become_plain_spaces(self):
        roles = (
            "Annan\u00a0medlem\u00a0i\u00a0bolagets\u00a0administrations-,\u00a0lednings-\u00a0eller\u00a0kontrollorgan",
            "Annan\u00a0ledande\u00a0befattningshavare",
        )
        for role in roles:
            row = export_row(**{"Befattning": role, "Person i ledande ställning": "Åsa\u00a0Bergman"})
            purchase = purchase_from_row(parse_insider_export(decode_export(export_bytes([row])))[0])
            self.assertEqual((purchase.role, purchase.person), ("Senior executive", "Åsa Bergman"))

    def test_purchase_from_row(self):
        row = parse_insider_export(decode_export(export_bytes([export_row()])))[0]
        purchase = purchase_from_row(row)
        self.assertEqual(purchase.person, "Åsa Bergman")
        self.assertEqual(purchase.role, "CEO")
        self.assertEqual(purchase.published, "2026-12-03")
        self.assertEqual(purchase.trade_date, "2026-12-02")
        self.assertEqual(purchase.shares, 5000.0)
        self.assertAlmostEqual(purchase.value, 762_000.0)

    def test_only_current_discretionary_share_purchases(self):
        left_out = [
            {"Karaktär": "Avyttring"},  # a sale
            {"Instrumenttyp": "Option"},
            {"Är kopplad till aktieprogram": "Ja"},
            {"Status": "Makulerad"},  # cancelled
            {"Volym": "0"},
            {"Pris": "0"},  # received, not bought
        ]
        for change in left_out:
            row = dict(zip(HEADER, export_row(**change), strict=True))
            self.assertIsNone(purchase_from_row(row), change)

    def test_the_window_is_fetched_in_parts(self):
        data = export_bytes([export_row(), export_row(**{"Karaktär": "Avyttring"})])
        with patch("weekly_close.fi_registers._get", return_value=data) as get:
            purchases = fetch_insider_purchases(date(2026, 12, 6), days=15)
        self.assertEqual(len(purchases), 1)
        asked = {(c.args[1]["Publiceringsdatum.From"], c.args[1]["Publiceringsdatum.To"]) for c in get.call_args_list}
        self.assertEqual(asked, {("2026-11-22", "2026-12-01"), ("2026-12-02", "2026-12-06")})

    def test_a_capped_answer_is_fetched_day_by_day(self):
        full = export_bytes([export_row()] * INSIDER_EXPORT_CAP)
        days = [export_bytes([export_row(**{"Transaktionsdatum": f"2026-12-0{n}"})]) for n in range(1, 6)]
        with patch("weekly_close.fi_registers._get", side_effect=[full, *days]) as get:
            purchases = fetch_insider_purchases(date(2026, 12, 6), days=7)
        self.assertEqual(get.call_count, 1 + 5)  # Monday to Friday
        self.assertEqual(len(purchases), 5)

    def test_one_failed_part_fails_the_whole(self):
        def answer(url, params):
            return export_bytes([export_row()]) if params["Publiceringsdatum.To"] == "2026-12-06" else None

        with patch("weekly_close.fi_registers._get", side_effect=answer):
            self.assertIsNone(fetch_insider_purchases(date(2026, 12, 6), days=14))

    def test_fills_of_one_order_become_one_purchase(self):
        fills = [export_row(Volym="100", Pris="10,00"), export_row(Volym="300", Pris="12,00"),
                 export_row(Volym="50", Pris="11,00", **{"Transaktionsdatum": "2026-12-01"})]
        rows = parse_insider_export(decode_export(export_bytes(fills)))
        merged = merge_same_day([purchase_from_row(row) for row in rows])
        self.assertEqual([(p.trade_date, p.shares) for p in merged], [("2026-12-02", 400.0), ("2026-12-01", 50.0)])
        self.assertAlmostEqual(merged[0].price, 11.5)

    def test_a_share_programme_is_not_a_cluster(self):
        # Three or more insiders, one day, one price: FI's programme column is often left empty.
        programme = [export_row(Pris="162,84", Volym=volume, **{"Person i ledande ställning": person})
                     for person, volume in (("Anna Ek", "73"), ("Bo Ek", "50"), ("Cia Ek", "4734"))]
        own_choice = export_row(Pris="163,10", **{"Person i ledande ställning": "Anna Ek"})
        with patch("weekly_close.fi_registers._get", return_value=export_bytes([*programme, own_choice])):
            purchases = fetch_insider_purchases(date(2026, 12, 6), days=1)
        self.assertEqual([(p.person, p.price) for p in purchases], [("Anna Ek", 163.10)])

    def test_two_at_the_same_price_or_unknown_prices_are_kept(self):
        def bought(person, price=10.0, trade="2026-12-01"):
            return Purchase("Sweco AB", person, "", "2026-12-01", trade, 100, price, "SEK")

        for kept in ([bought("A"), bought("B")], [bought("A"), bought("A"), bought("B")],
                     [bought(name, None) for name in "ABC"],
                     [bought("A"), bought("B"), bought("C", trade="2026-12-02")]):
            self.assertEqual(drop_joint_purchases(kept), kept)

    def test_relatives_and_the_most_telling_role(self):
        row = export_row(Befattning="Styrelseledamot, Ekonomichef/finanschef/finansdirektör", **{"Närstående": "Ja"})
        purchase = purchase_from_row(parse_insider_export(decode_export(export_bytes([row])))[0])
        self.assertEqual((purchase.role, purchase.related), ("CFO", True))

    def test_failure_gives_none(self):
        with patch("weekly_close.fi_registers._get", return_value=None):
            self.assertIsNone(fetch_insider_purchases(date(2026, 12, 6)))

    def test_one_timeout_is_tried_again(self):
        data = export_bytes([export_row()])
        with patch("weekly_close.fi_registers._get", side_effect=[None, data]) as get:
            self.assertEqual(len(fetch_insider_purchases(date(2026, 12, 6), days=1)), 1)
        self.assertEqual(get.call_count, 2)

    def test_a_middle_name_does_not_make_two_people(self):
        self.assertEqual(person_key("Adam Ian Lundin"), person_key("Adam Lundin"))
        self.assertNotEqual(person_key("Adam Lundin"), person_key("Jack Lundin"))

    def test_cluster(self):
        def bought(person, issuer="Sweco AB (publ)"):
            return Purchase(issuer, person, "", "2026-12-01", "2026-12-01", 100, 10.0, "SEK")

        purchases = [bought("A"), bought("A"), bought("B"), bought("C", issuer="Other AB")]
        summary = summarize_purchases(purchases, "Sweco AB")
        self.assertEqual(len(summary.purchases), 3)
        self.assertEqual(summary.people, 2)
        self.assertTrue(summary.cluster)
        self.assertFalse(summarize_purchases([bought("A")], "Sweco AB").cluster)
        self.assertIsNone(summarize_purchases(purchases, "Volvo AB"))
        self.assertIsNone(summarize_purchases(purchases, None))

    def test_cluster_line(self):
        self.assertEqual(
            cluster_buy_line([("SWEC-B.ST", 3), ("VOLV-B.ST", 2)], 14),
            "**Insider cluster buys:** SWEC-B.ST (3 insiders), VOLV-B.ST (2 insiders) in the last 14 days.",
        )
        self.assertIsNone(cluster_buy_line([], 14))


def ods_bytes(rows: list[list[object]]) -> bytes:
    """A minimal OpenDocument spreadsheet; numbers as float cells, plus padding like FI's file."""
    def cell(value):
        if value is None:
            return '<table:table-cell table:number-columns-repeated="1000"/>'
        if isinstance(value, tuple):  # ("percentage", 0.0123): stored as a fraction
            return (f'<table:table-cell office:value-type="{value[0]}" office:value="{value[1]}">'
                    f'<text:p>{value[1]:.2%}</text:p></table:table-cell>')
        if isinstance(value, float):
            return (f'<table:table-cell office:value-type="float" office:value="{value}">'
                    f'<text:p>{value:.2f}</text:p></table:table-cell>')
        return f'<table:table-cell office:value-type="string"><text:p>{value}</text:p></table:table-cell>'

    body = "".join("<table:table-row>" + "".join(cell(v) for v in row) + cell(None) + "</table:table-row>"
                   for row in rows)
    body += '<table:table-row table:number-rows-repeated="100000"><table:table-cell/></table:table-row>'
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        f'<office:body><office:spreadsheet><table:table table:name="Sheet1">{body}'
        '</table:table></office:spreadsheet></office:body></office:document-content>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", content)
    return buffer.getvalue()


def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def xlsx_bytes(rows: list[list[object]]) -> bytes:
    """A minimal Excel workbook: strings shared, numbers inline, dates as Excel day numbers."""
    from datetime import date as day

    shared: list[str] = []
    xml_rows = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{chr(ord('A') + c)}{r}"
            if isinstance(value, float):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            elif isinstance(value, str) and len(value) == 10 and value[4] == "-":
                serial = (day.fromisoformat(value) - day(1899, 12, 30)).days
                cells.append(f'<c r="{ref}" s="1"><v>{serial}</v></c>')
            else:
                shared.append(str(value))
                cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    strings = "".join(f"<si><t>{text}</t></si>" for text in shared)
    return _zip({
        "xl/workbook.xml": f"<workbook {ns}/>",
        "xl/sharedStrings.xml": f"<sst {ns}>{strings}</sst>",
        "xl/worksheets/sheet1.xml": f"<worksheet {ns}><sheetData>{''.join(xml_rows)}</sheetData></worksheet>",
    })


AGGREGATE_ROWS = [
    ["Blankningsregister - aggregerade positioner"],
    ["Uppdaterad 2026-12-04"],
    [],
    ["Emittentens namn", "LEI", "Summa blankning %", "Datum för senaste position"],
    ["Sweco AB (publ)", "LEI1", 1.2345, "2026-12-03"],
    ["AB Volvo", "LEI2", 0.51, "2026-12-01"],
]


class TestShortRegister(unittest.TestCase):
    def test_reads_ods_with_exact_numbers(self):
        rows = read_ods_rows(ods_bytes(AGGREGATE_ROWS))
        self.assertEqual(rows[2], AGGREGATE_ROWS[3])
        self.assertEqual(rows[3][2], "1.2345")
        self.assertEqual(len(rows), 5)  # empty rows and padding dropped

    def test_parse_aggregate(self):
        positions = parse_short_aggregate(read_ods_rows(ods_bytes(AGGREGATE_ROWS)))
        self.assertAlmostEqual(positions["sweco"].percent, 0.012345)
        self.assertEqual(positions["sweco"].as_of, "2026-12-03")
        self.assertAlmostEqual(positions["volvo"].percent, 0.0051)

    def test_columns_found_by_header(self):
        reordered = [["Datum", "LEI", "Namn", "Position i procent"], ["2026-12-01", "X", "Sweco AB", "2,5"]]
        positions = parse_short_aggregate(reordered)
        self.assertAlmostEqual(positions["sweco"].percent, 0.025)
        self.assertEqual(parse_short_aggregate([["no header"]]), {})

    def test_percentage_cells_read_as_percent(self):
        data = ods_bytes([["x", ("percentage", 0.0123)]])
        self.assertAlmostEqual(float(read_ods_rows(data)[0][1]), 1.23)

    def test_reads_xlsx_too(self):
        positions = parse_short_aggregate(read_spreadsheet_rows(xlsx_bytes(AGGREGATE_ROWS)))
        self.assertAlmostEqual(positions["sweco"].percent, 0.012345)
        self.assertEqual(positions["sweco"].as_of, "2026-12-03")  # stored as an Excel day number
        self.assertEqual(positions["volvo"].as_of, "2026-12-01")
        with self.assertRaises(ValueError):
            read_spreadsheet_rows(_zip({"other.txt": "x"}))

    def test_falls_back_to_the_old_address(self):
        answers = {SHORT_AGGREGATE_URLS[0]: None, SHORT_AGGREGATE_URLS[1]: ods_bytes(AGGREGATE_ROWS)}
        with patch("weekly_close.fi_registers._get", side_effect=lambda url, quiet=False: answers.get(url)) as get:
            self.assertIn("sweco", fetch_short_positions())
        self.assertIn(SHORT_AGGREGATE_URLS[1], [c.args[0] for c in get.call_args_list])

    def test_uses_the_link_on_fis_page_first(self):
        page = (b'<a href="/sv/vara-register/fis-marknadsregister/blankning/GetAggregerade?format=xlsx&amp;x=1">'
                b'Aggregerade positioner</a><link href="/css/aggregate.css">')
        found = "https://www.fi.se/sv/vara-register/fis-marknadsregister/blankning/GetAggregerade?format=xlsx&x=1"
        answers = {SHORT_REGISTER_PAGES[0]: page, found: xlsx_bytes(AGGREGATE_ROWS),
                   SHORT_AGGREGATE_URLS[0]: b"<html>not found page</html>"}
        with patch("weekly_close.fi_registers._get", side_effect=lambda url, quiet=False: answers.get(url)) as get:
            self.assertIn("sweco", fetch_short_positions())
        self.assertIn(found, [c.args[0] for c in get.call_args_list])
        self.assertNotIn(SHORT_AGGREGATE_URLS[1], [c.args[0] for c in get.call_args_list])

    def test_an_html_answer_is_not_the_file(self):
        answers = {SHORT_AGGREGATE_URLS[0]: b"<html>moved</html>", SHORT_AGGREGATE_URLS[1]: ods_bytes(AGGREGATE_ROWS)}
        with patch("weekly_close.fi_registers._get", side_effect=lambda url, quiet=False: answers.get(url)):
            self.assertIn("sweco", fetch_short_positions())

    def test_reads_the_table_on_fis_page(self):
        rows = "".join(
            f"<tr><td><a href='/e?id={i}'>Company {i} AB</a></td><td>LEI{i}</td><td>2026-12-0{i % 5 + 1}</td>"
            f"<td>{i % 3},{i:02d}</td></tr>"
            for i in range(60)
        )
        page = ("<table><thead><tr><th>Emittentens namn</th><th>Emittentens LEI-kod</th>"
                "<th>Positionsdatum senaste position</th><th>Summa blankning %</th></tr></thead>"
                f"<tbody>{rows}<tr><td>Sweco AB (publ)</td><td>X</td><td>2026-12-03</td><td>1,23</td></tr>"
                "</tbody></table>").encode()
        with patch("weekly_close.fi_registers._get", side_effect=lambda url, quiet=False: page) as get:
            positions = fetch_short_positions()
        self.assertEqual(len(positions), 61)
        self.assertAlmostEqual(positions["sweco"].percent, 0.0123)
        self.assertEqual(positions["sweco"].as_of, "2026-12-03")
        get.assert_called_once()  # no file download needed

    def test_a_short_table_is_not_trusted(self):
        page = (b"<table><tr><th>Namn</th><th>LEI</th><th>Datum</th><th>Summa blankning %</th></tr>"
                b"<tr><td>Sweco AB</td><td>X</td><td>2026-12-03</td><td>1,23</td></tr></table>")
        answers = {SHORT_REGISTER_PAGES[0]: page, SHORT_AGGREGATE_URLS[1]: ods_bytes(AGGREGATE_ROWS)}
        with patch("weekly_close.fi_registers._get", side_effect=lambda url, quiet=False: answers.get(url)):
            positions = fetch_short_positions()
        self.assertAlmostEqual(positions["sweco"].percent, 0.012345)  # from the file, not the page

    def test_html_table_rows(self):
        self.assertEqual(
            html_table_rows("<p>x</p><table><tr><th> A </th><td>b <b>c</b></td></tr><tr></tr></table>"),
            [["A", "b c"]],
        )

    def test_aggregate_links(self):
        page = ('<a href="GetBlankningsregisterAggregat/">x</a> <script src="/js/aggregate.js"></script>'
                ' <a href="/sv/other">y</a>')
        self.assertEqual(
            aggregate_links(page, "https://www.fi.se/sv/vara-register/blankningsregistret/"),
            ["https://www.fi.se/sv/vara-register/blankningsregistret/GetBlankningsregisterAggregat/"],
        )

    def test_fetch(self):
        with patch("weekly_close.fi_registers._get", return_value=ods_bytes(AGGREGATE_ROWS)):
            self.assertIn("sweco", fetch_short_positions())
        with patch("weekly_close.fi_registers._get", return_value=b"<html>not a spreadsheet</html>"):
            self.assertIsNone(fetch_short_positions())
        with patch("weekly_close.fi_registers._get", return_value=None):
            self.assertIsNone(fetch_short_positions())


class TestRequests(unittest.TestCase):
    def test_asks_for_gzip_and_unpacks_it(self):
        # FI answers 404 for its files when a request asks for "identity", which urllib does by default,
        # and compresses its pages when it may. The files themselves come as they are.
        for encoding, body in (("gzip", gzip.compress(b"<table>")), (None, b"<table>")):
            with patch("weekly_close.fi_registers.urllib.request.urlopen") as urlopen:
                response = urlopen.return_value.__enter__.return_value
                response.read.return_value = body
                response.headers = {"Content-Encoding": encoding} if encoding else {}
                self.assertEqual(_get("https://www.fi.se/file"), b"<table>")
            self.assertEqual(urlopen.call_args.args[0].get_header("Accept-encoding"), "gzip")


class TestShortHistory(unittest.TestCase):
    def registers(self, shorts, history=None):
        return Registers(today=date(2026, 12, 6), shorts=shorts, history=history or ShortHistory())

    def test_weekly_change(self):
        history = ShortHistory(tickers={"SWEC-B.ST": {"2026-11-29": 0.0087, "2026-12-03": 0.02}})
        registers = self.registers({"sweco": ShortPosition("Sweco AB", 0.0123, "2026-12-03")}, history)
        summary = registers.short_interest("SWEC-B.ST", "Sweco AB (publ)")
        # 3 December is too recent to be "last week"; 29 November is used.
        self.assertAlmostEqual(summary.change, 0.0036)
        self.assertEqual(summary.previous_day, "2026-11-29")
        self.assertEqual(history.tickers["SWEC-B.ST"]["2026-12-06"], 0.0123)

    def test_first_run_has_no_change(self):
        registers = self.registers({"sweco": ShortPosition("Sweco AB", 0.0123, "2026-12-03")})
        summary = registers.short_interest("SWEC-B.ST", "Sweco AB")
        self.assertAlmostEqual(summary.percent, 0.0123)
        self.assertIsNone(summary.change)

    def test_dropped_below_the_threshold(self):
        history = ShortHistory(tickers={"SWEC-B.ST": {"2026-11-29": 0.006}})
        summary = self.registers({}, history).short_interest("SWEC-B.ST", "Sweco AB")
        self.assertIsNone(summary.percent)
        self.assertAlmostEqual(summary.change, -0.006)

    def test_never_shorted_shows_nothing_but_is_remembered(self):
        registers = self.registers({})
        self.assertIsNone(registers.short_interest("SWEC-B.ST", "Sweco AB"))
        self.assertEqual(registers.history.tickers["SWEC-B.ST"], {"2026-12-06": None})

    def test_failed_register_records_nothing(self):
        registers = self.registers(None)
        self.assertIsNone(registers.short_interest("SWEC-B.ST", "Sweco AB"))
        self.assertEqual(registers.history.tickers, {})

    def test_save_load_and_prune(self):
        history = ShortHistory(tickers={"SWEC-B.ST": {"2026-12-06": 0.01, "2026-09-01": 0.02}, "OLD.ST": {"2026-01-01": None}})
        history.prune(date(2026, 12, 6))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "short_interest.json"
            save_short_history(history, path)
            self.assertEqual(load_short_history(path).tickers, {"SWEC-B.ST": {"2026-12-06": 0.01}})
            path.write_text("not json", encoding="utf-8")
            self.assertEqual(load_short_history(path).tickers, {})
            self.assertEqual(load_short_history(Path(tmp) / "missing.json").tickers, {})

    def test_load_registers_never_raises(self):
        with patch("weekly_close.fi_registers.fetch_insider_purchases", side_effect=RuntimeError("x")), \
                patch("weekly_close.fi_registers.fetch_short_positions", side_effect=RuntimeError("y")), \
                patch("weekly_close.fi_registers.load_short_history", return_value=ShortHistory()):
            registers = load_registers(date(2026, 12, 6))
        self.assertIsNone(registers.purchases)
        self.assertIsNone(registers.shorts)


if __name__ == "__main__":
    unittest.main()
