"""Download US insider purchases since 2006 from the SEC's quarterly data sets, for the backtest.

    uv run python scripts/us_register.py [--out FOLDER]

The SEC only serves automated downloads that name a contact, so the
environment variable ``SEC_CONTACT`` has to hold one; it goes to sec.gov and
nowhere else. Keeps open-market purchases (transaction code P on Form 4),
one CSV per quarter, in ``output/backtest/us/`` (gitignored).
"""
import argparse
import csv
import io
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime
from pathlib import Path

# The SEC has put newer quarters in the second folder.
FOLDERS = ("structureddata", "datastandardsinnovation")
URL = "https://www.sec.gov/files/{folder}/data/insider-transactions-data-sets/{quarter}_form345.zip"
FIELDS = (
    "accession", "filed", "issuer_cik", "issuer", "symbol", "person_cik", "person", "relation", "title",
    "security", "trade_date", "shares", "price", "held_after", "direct", "plan",
)


def table(archive: zipfile.ZipFile, name: str):
    with archive.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace"), delimiter="\t")


def iso(text: str | None) -> str:
    """"31-MAR-2020" as "2020-03-31"."""
    try:
        return datetime.strptime((text or "").strip().title(), "%d-%b-%Y").date().isoformat()
    except ValueError:
        return ""


def purchases(archive: zipfile.ZipFile):
    """One line per purchase; one filed by several people together counts as the first one's."""
    trades = [
        t for t in table(archive, "NONDERIV_TRANS.tsv") if t["TRANS_CODE"] == "P" and t["TRANS_ACQUIRED_DISP_CD"] == "A"
    ]
    wanted = {t["ACCESSION_NUMBER"] for t in trades}
    filings = {
        f["ACCESSION_NUMBER"]: f
        for f in table(archive, "SUBMISSION.tsv")
        if f["ACCESSION_NUMBER"] in wanted and f["DOCUMENT_TYPE"] == "4"
    }
    owners: dict[str, dict] = {}
    for owner in table(archive, "REPORTINGOWNER.tsv"):
        if owner["ACCESSION_NUMBER"] in filings:
            owners.setdefault(owner["ACCESSION_NUMBER"], owner)
    for t in trades:
        filing, owner = filings.get(t["ACCESSION_NUMBER"]), owners.get(t["ACCESSION_NUMBER"])
        if filing is None or owner is None:
            continue
        yield (
            t["ACCESSION_NUMBER"], iso(filing["FILING_DATE"]), filing["ISSUERCIK"], filing["ISSUERNAME"],
            filing["ISSUERTRADINGSYMBOL"], owner["RPTOWNERCIK"], owner["RPTOWNERNAME"],
            owner["RPTOWNER_RELATIONSHIP"], owner.get("RPTOWNER_TITLE", ""), t["SECURITY_TITLE"],
            iso(t["TRANS_DATE"]), t["TRANS_SHARES"], t["TRANS_PRICEPERSHARE"], t["SHRS_OWND_FOLWNG_TRANS"],
            t["DIRECT_INDIRECT_OWNERSHIP"], filing.get("AFF10B5ONE", ""),
        )


def download(quarter: str, contact: str) -> bytes | None:
    """The quarter's archive; None when the SEC has not published it."""
    for folder in FOLDERS:
        url = URL.format(folder=folder, quarter=quarter)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": contact}), timeout=90) as answer:
                return answer.read()
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("output/backtest/us"))
    folder = parser.parse_args().out
    contact = os.environ.get("SEC_CONTACT")
    if not contact:
        sys.exit("Set SEC_CONTACT first; the SEC refuses downloads that name no contact.")
    folder.mkdir(parents=True, exist_ok=True)
    for year in range(2006, date.today().year + 1):
        for number in range(1, 5):
            quarter = f"{year}q{number}"
            path = folder / f"{quarter}.csv"
            if path.exists():
                continue
            data = download(quarter, contact)
            if data is None:
                continue
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                rows = list(purchases(archive))
            with path.open("w", encoding="utf-8", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(FIELDS)
                writer.writerows(rows)
            print(quarter, len(rows), flush=True)
            time.sleep(0.5)


if __name__ == "__main__":
    main()
