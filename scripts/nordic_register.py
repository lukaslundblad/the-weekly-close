"""Download Norwegian, Danish and Finnish insider notices since July 2016, for the backtest.

    uv run python scripts/nordic_register.py lists      # every notice's headline, by month
    uv run python scripts/nordic_register.py texts --source nasdaq   # each notice's text; can be resumed

Sources, both free and open: Oslo Børs' NewsWeb and Nasdaq's Nordic company
news. Everything is kept in ``output/backtest/nordic/`` (gitignored).
"""
import argparse
import json
import random
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from weekly_close.nordic_insiders import page_text

CACHE = Path("output/backtest/nordic")
FIRST_DAY = date(2016, 7, 1)
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; insider-research/1.0)"}
WORKERS = 12
OSLO = "https://api3.oslo.oslobors.no/v1/newsreader"
OSLO_MANAGERS = 1102  # NewsWeb's category for managers' transactions
NASDAQ = "https://api.news.eu.nasdaq.com/news/query.action"
NASDAQ_PAGE = 200
NASDAQ_LISTS = ("NordicMainMarkets", "NordicFirstNorth")
NASDAQ_CITIES = ("Copenhagen", "Helsinki")  # Stockholm's insiders are in Finansinspektionen's register


def get(url: str) -> bytes | None:
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=40) as answer:
                return answer.read()
        except OSError:
            time.sleep(3 * (attempt + 1))
    return None


def oslo_list(first: date, last: date) -> list[dict]:
    query = urllib.parse.urlencode({"category": OSLO_MANAGERS, "fromDate": first, "toDate": last})
    data = json.loads(get(f"{OSLO}/list?{query}") or b"{}").get("data")
    if data is None:
        raise RuntimeError(f"NewsWeb did not answer for {first}")
    if data.get("overflow") and first < last:  # the answer was cut short
        middle = first + (last - first) // 2
        return oslo_list(first, middle) + oslo_list(middle + timedelta(days=1), last)
    return [
        {"source": "oslo", "id": m["messageId"], "published": m["publishedTime"], "company": m["issuerName"],
         "symbol": m["issuerSign"], "title": m["title"], "market": m["markets"], "corrects": m["correctionForMessageId"],
         "files": m["numbAttachments"]}
        for m in data["messages"]
    ]


def nasdaq_list(first: date, last: date) -> list[dict]:
    def stamp(day: date) -> int:
        return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)

    found = []
    for name in NASDAQ_LISTS:
        start = 0
        while True:
            query = urllib.parse.urlencode({
                "type": "json", "showAttachments": "true", "showCnsSpecific": "true", "showCompany": "true",
                "countResults": "true", "globalGroup": "exchangeNotice", "globalName": name, "displayLanguage": "en",
                "timeZone": "CET", "dateMask": "yyyy-MM-dd HH:mm:ss", "cnscategory": "Managers' Transactions",
                "fromDate": stamp(first), "toDate": stamp(last + timedelta(days=1)), "limit": NASDAQ_PAGE, "start": start,
                "dir": "ASC",
            })
            answer = get(f"{NASDAQ}?{query}")
            if answer is None:
                raise RuntimeError(f"Nasdaq did not answer for {first}")
            page = json.loads(answer)["results"]["item"]
            found += page
            start += NASDAQ_PAGE
            if len(page) < NASDAQ_PAGE:
                break
    return [
        {"source": "nasdaq", "id": m["disclosureId"], "published": m["published"], "company": m["company"],
         "title": m["headline"], "market": m["market"], "language": m["language"], "url": m["messageUrl"],
         "files": [a["attachmentUrl"] for a in m.get("attachment", [])]}
        for m in found if any(city in m["market"] for city in NASDAQ_CITIES)
    ]


def fetch_lists(until: date) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    months = []
    day = FIRST_DAY
    while day <= until:
        after = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
        months.append((day, min(after - timedelta(days=1), until)))
        day = after

    def one(job) -> None:
        source, (first, last) = job
        path = CACHE / "lists" / f"{source.__name__}_{first}.json"
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(source(first, last), ensure_ascii=False), encoding="utf-8")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, [(source, month) for source in (oslo_list, nasdaq_list) for month in months]))


def load_lists() -> list[dict]:
    return [m for path in sorted((CACHE / "lists").glob("*.json")) for m in json.loads(path.read_text(encoding="utf-8"))]


def fetch_text(notice: dict) -> str | None:
    if notice["source"] == "oslo":
        answer = get(f"{OSLO}/message?messageId={notice['id']}")
        return json.loads(answer)["data"]["message"].get("body") or "" if answer else None
    answer = get(notice["url"])
    return page_text(answer.decode("utf-8", errors="replace")) if answer else None


def load_texts() -> dict[tuple[str, int], str]:
    texts = {}
    for path in sorted(CACHE.glob("texts*.jsonl")):
        with path.open(encoding="utf-8", newline="\n") as lines:
            for line in lines:
                if line.endswith("\n"):  # an interrupted run can leave half a line
                    entry = json.loads(line)
                    texts[(entry["source"], entry["id"])] = entry["text"]
    return texts


def fetch_texts(source: str, seconds: float) -> None:
    """The texts not fetched yet; Danish and Finnish notices only in English, which nearly all are."""
    have = load_texts()
    wanted = [m for m in load_lists() if m["source"] == source
              and (m["source"], m["id"]) not in have and m.get("language", "en") == "en"]
    random.Random(0).shuffle(wanted)  # a stopped run leaves an even sample of all years
    stop = time.monotonic() + seconds
    lock = threading.Lock()
    done = 0
    with (CACHE / f"texts_{source}.jsonl").open("a", encoding="utf-8") as out, ThreadPoolExecutor(WORKERS) as pool:
        def one(notice: dict) -> None:
            nonlocal done
            if time.monotonic() > stop:
                return
            text = fetch_text(notice)
            if text is not None:
                with lock:
                    out.write(json.dumps({"source": notice["source"], "id": notice["id"], "text": text}, ensure_ascii=False) + "\n")
                    done += 1

        list(pool.map(one, wanted))
    print(f"{done} of {len(wanted)} missing texts fetched")


def fetch_files() -> None:
    """The PDF forms of Danish notices, as text that keeps the columns (``pdftotext`` must be installed)."""
    path = CACHE / "files_copenhagen.jsonl"
    have = {json.loads(line)["id"] for line in path.open(encoding="utf-8")} if path.exists() else set()
    wanted = [m for m in load_lists() if m["source"] == "nasdaq" and "Copenhagen" in m["market"]
              and m["language"] == "en" and m["files"] and m["id"] not in have]
    random.Random(0).shuffle(wanted)
    lock = threading.Lock()
    with path.open("a", encoding="utf-8") as out, ThreadPoolExecutor(WORKERS) as pool:
        def one(notice: dict) -> None:
            texts = []
            for url in notice["files"][:5]:
                data = get(url)
                if data and data.startswith(b"%PDF"):
                    texts.append(subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True)
                                 .stdout.decode("utf-8", errors="replace"))
            with lock:
                out.write(json.dumps({"id": notice["id"], "texts": texts}, ensure_ascii=False) + "\n")
                out.flush()

        list(pool.map(one, wanted))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("lists", "texts", "files"))
    parser.add_argument("--source", choices=("oslo", "nasdaq"), default="oslo", help="whose texts to fetch")
    parser.add_argument("--until", type=date.fromisoformat, default=date.today())
    parser.add_argument("--seconds", type=float, default=1e9, help="stop fetching texts after this long")
    args = parser.parse_args()
    if args.step == "lists":
        fetch_lists(args.until)
    elif args.step == "files":
        fetch_files()
    else:
        fetch_texts(args.source, args.seconds)


if __name__ == "__main__":
    main()
