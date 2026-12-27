"""A whole report built from fixed, offline data, for end-to-end render tests.

Every network source the builder uses is replaced with deterministic data,
and "now" is fixed, so the same inputs always give the same report. The
golden files in ``tests/data/`` were produced with this fixture.
"""
from __future__ import annotations

import datetime as dt
import math
from contextlib import ExitStack, contextmanager
from unittest.mock import patch

import pandas as pd

NOW = dt.datetime(2026, 12, 6, 7, 30, 0)
TICKERS = ["SWEC-B.ST", "VOLV-B.ST", "NOPRICE.ST", "BROKEN.ST"]


class FixedDatetime(dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.replace(tzinfo=tz) if tz else NOW


class FixedDate(dt.date):
    @classmethod
    def today(cls):
        return NOW.date()


def _history(seed: float, drift: float, days: int = 180) -> pd.DataFrame:
    index = pd.bdate_range(end=NOW.date() - dt.timedelta(days=2), periods=days)
    closes = [seed * (1 + drift) ** i * (1 + 0.02 * math.sin(i / 3)) for i in range(days)]
    opens = [c * 0.995 for c in closes]
    volumes = [100_000 + 5_000 * (i % 7) + (60_000 if i >= days - 5 else 0) for i in range(days)]
    return pd.DataFrame({"Open": opens, "Close": closes, "Volume": volumes}, index=index)


HISTORIES = {
    "SWEC-B.ST": _history(150.0, 0.001),
    "VOLV-B.ST": _history(280.0, -0.0008),
    "BROKEN.ST": _history(50.0, 0.0),
    "^OMX": _history(2500.0, 0.0005),
    "^OMXSPI": _history(900.0, 0.0005, days=100),
    "^OMXS30": _history(2400.0, 0.0005, days=90),
    "^GSPC": _history(6000.0, 0.0007),
}

METRICS = {
    "SWEC-B.ST": {
        "pe_ratio": 24.31, "forward_pe": 21.5, "peg_ratio": None, "eps": 6.12,
        "dividend_yield": 0.0185, "market_cap": 52_235_415_552, "beta": 0.92,
        "fifty_two_week_low": 120.0, "fifty_two_week_high": 190.5,
        "average_volume": 310_000, "currency": "SEK",
    },
    "VOLV-B.ST": {
        "pe_ratio": 11.2, "forward_pe": None, "peg_ratio": 1.4, "eps": 22.4,
        "dividend_yield": None, "market_cap": 520_000_000_000, "beta": 1.21,
        "fifty_two_week_low": 230.0, "fifty_two_week_high": 320.0,
        "average_volume": 4_200_000, "currency": "SEK",
    },
    "BROKEN.ST": {"currency": "SEK"},
}

FUNDAMENTALS = {
    "SWEC-B.ST": {
        "ev_to_ebit": 19.84, "gross_profit_to_assets": 0.4123, "roic": 0.1187,
        "operating_margin": 0.0912, "operating_margin_change": 0.0085,
        "f_score": 7, "f_score_checks": 9, "net_debt_to_ebitda": 1.42, "interest_cover": 11.8,
        "fcf_yield": 0.0461, "dividend_cover": 1.9,
    },
    "VOLV-B.ST": {
        "ev_to_ebit": 9.6, "gross_profit_to_assets": 0.2201, "roic": None,
        "operating_margin": 0.121, "operating_margin_change": -0.0143,
        "f_score": 5, "f_score_checks": 8, "net_debt_to_ebitda": -0.3, "interest_cover": None,
        "fcf_yield": None, "dividend_cover": None,
    },
}

MOMENTUM = {"SWEC-B.ST": 0.1834, "VOLV-B.ST": -0.0721}

NEWS = {
    "SWEC-B.ST": [
        {"title": "Sweco wins <big> contract", "publisher": "Reuters", "link": "https://example.com/a?utm=1"},
        {"title": "Sweco CEO interview", "publisher": "DI", "link": "https://example.com/b"},
    ],
}

SNAPSHOTS = {
    "SWEC-B.ST": {
        "name": "Sweco AB (publ)", "sector": "Industrials", "industry": "Engineering & Construction",
        "country": "Sweden", "website": "https://www.sweco.se",
        "long_business_summary": "Sweco AB provides architecture and engineering consultancy services. It was founded in 1889.",
    },
    "VOLV-B.ST": {"name": None, "sector": "N/A", "industry": "N/A", "country": "N/A", "website": "N/A",
                  "long_business_summary": "N/A"},
}

PRESS = {
    "Sweco AB": [
        {"title": "Interim report January-September 2026", "link": "https://news.cision.com/sweco/r/q3",
         "pubDate": "2026-11-12T07:00:00+00:00", "type": "FinancialReport", "content": "Net sales rose 6%."},
        {"title": "Sweco appoints new CFO", "link": "https://news.cision.com/sweco/r/cfo",
         "pubDate": "2026-11-20T08:00:00+00:00", "type": "Other"},
    ],
}

OWNERSHIP = {
    "SWEC-B.ST": {"major_holders": "Investment AB Latour (21%)", "institutional_percent": 0.4512,
                  "insider_percent": 0.0231},
}

INSIDERS = {
    "VOLV-B.ST": [{"Insider": "Jane Doe", "Transaction": "Purchase", "Shares": 1000, "Value": 280000}],
}

ANALYSTS = {
    "SWEC-B.ST": [{"period": "0m", "strongBuy": 1, "buy": 3, "hold": 2, "sell": 0, "strongSell": 0}],
}

CALENDAR = {
    "SWEC-B.ST": [{"Earnings Date": "2026-12-10", "Earnings Average": 1.85, "Earnings Low": 1.7,
                   "Earnings High": 2.0, "Ex-Dividend Date": "2026-04-23"}],
    "VOLV-B.ST": [{"Earnings Date": "2027-01-28"}],
}

def _watchlist():
    from weekly_close.watchlist import Entry

    return [
        Entry("SWEC-B.ST", "Sweco AB", "steady margin gains", "operating_margin > 8% and ev_ebit < 18"),
        Entry("VOLV-B.ST", "Volvo", "cheap cyclical", "pe < 12"),
        Entry("NOPRICE.ST", None, None, "pe < 10"),
    ]


WATCHLIST = _watchlist()


def _estimates():
    from weekly_close.report.model import EarningsSurprise, Estimates, EstimateRevisions

    return {
        "SWEC-B.ST": Estimates(
            surprise=EarningsSurprise(quarter="2026-10-23", actual=1.92, estimate=1.76, surprise=0.0909),
            revisions=EstimateRevisions(period="this year", up_30d=3, down_30d=1, change_90d=0.042),
        ),
        "VOLV-B.ST": Estimates(revisions=EstimateRevisions(period="this year", up_30d=0, down_30d=4)),
    }


ESTIMATES = _estimates()


def _dividends():
    from weekly_close.dividends import dividends_from

    today = NOW.date()
    return {
        "SWEC-B.ST": dividends_from(
            [(dt.date(2021, 4, 23), 2.2), (dt.date(2022, 4, 22), 2.45), (dt.date(2023, 4, 21), 2.7),
             (dt.date(2024, 4, 22), 2.95), (dt.date(2025, 4, 30), 3.3), (dt.date(2026, 4, 23), 3.7)],
            today, payout=0.5632,
        ),
        "VOLV-B.ST": dividends_from([], today),
    }


DIVIDENDS = _dividends()


def _peers():
    from weekly_close.report.model import PeerCompany, PeerComparison

    return {
        "SWEC-B.ST": PeerComparison(
            own=PeerCompany("SWEC-B.ST", "Sweco AB (publ)", 18.5, 12.4, 4.6, 0.104, 0.061, 0.19),
            companies=[
                PeerCompany("AFRY.ST", "AFRY AB", 14.2, 9.1, 1.4, 0.071, 0.012, 0.09),
                PeerCompany("REJL-B.ST", "Rejlers AB (publ)", 15.8, 8.7, 2.2, 0.082, 0.048, 0.13),
                PeerCompany("WSP.TO", "WSP Global Inc.", 29.6, 15.3, 3.4, 0.093, 0.082, 0.12),
                PeerCompany("ARCAD.AS", "Arcadis NV", 16.1, None, 2.9, 0.088, -0.004, 0.18),
            ],
            basis="engineering consultants",
        ),
    }


PEERS = _peers()


RIKSBANK = {
    "SECBREPOEFF": [("2026-11-20", 1.75), ("2026-11-27", 1.75), ("2026-12-04", 1.75)],
    "SETB3MBENCH": [("2026-11-26", 1.92), ("2026-11-27", 1.93), ("2026-12-04", 1.88)],
    "SEGVB2YC": [("2026-11-27", 1.71), ("2026-12-03", 1.66), ("2026-12-04", 1.64)],
}


def _riksbank(url):
    """The SWEA API's answer for one series (``.../Observations/<series>/<from>/<to>``); 10-year missing."""
    series = url.split("/Observations/")[1].split("/")[0]
    if series not in RIKSBANK:
        raise OSError("HTTP Error 404")
    return [{"date": day, "value": value} for day, value in RIKSBANK[series]]


def _registers():
    """Finansinspektionen data: two Sweco insiders bought (a cluster), and last week's short interest."""
    from weekly_close.fi_registers import Purchase, Registers, ShortHistory, ShortPosition

    purchases = [
        Purchase(issuer="Sweco AB (publ)", person="Åsa Bergman", role="CEO", published="2026-12-03",
                 trade_date="2026-12-02", shares=5_000, price=152.4, currency="SEK"),
        Purchase(issuer="Sweco AB (publ)", person="Jonas Eriksson", role="CFO", published="2026-11-27",
                 trade_date="2026-11-26", shares=1_200, price=148.0, currency="SEK"),
        Purchase(issuer="Other Company AB", person="Someone Else", role="Chair", published="2026-12-01",
                 trade_date="2026-12-01", shares=100, price=10.0, currency="SEK"),
    ]
    shorts = {
        "sweco": ShortPosition(issuer="Sweco AB (publ)", percent=0.0123, as_of="2026-12-03"),
        "volvo": ShortPosition(issuer="AB Volvo", percent=0.0051, as_of="2026-12-01"),
    }
    history = ShortHistory(tickers={"SWEC-B.ST": {"2026-11-29": 0.0087}})
    return Registers(today=NOW.date(), purchases=purchases, shorts=shorts, history=history)


WORLD_SYMBOLS = ("^OMX", "^GSPC", "SEK=X", "GC=F", "^TNX")


def _world_closes():
    closes = {}
    for i, symbol in enumerate(WORLD_SYMBOLS):
        base = {"^TNX": 4.2, "SEK=X": 10.5}.get(symbol, 1000.0 * (i + 1))
        values = [base * (1 + 0.004 * math.sin(n / 2 + i)) for n in range(130)]
        values[-1] *= 1.06 if symbol == "GC=F" else 1.0
        closes[symbol] = pd.Series(values, index=pd.bdate_range(end="2026-12-04", periods=130))
    return closes


def _section_patch(name, value=None, **kwargs):
    return patch(f"weekly_close.report.builder.{name}", value, **kwargs) if value is not None else patch(
        f"weekly_close.report.builder.{name}", **kwargs
    )


def _stock_data(ticker, days):
    if ticker == "BROKEN.ST":
        return HISTORIES[ticker]
    history = HISTORIES.get(ticker)
    return None if history is None else history.copy()


def _metrics(ticker):
    if ticker == "BROKEN.ST":
        raise RuntimeError("unexpected response shape")
    return dict(METRICS.get(ticker, {}))


def _press(name, ticker=None, max_items=5, fetch_content=False):
    return [dict(item) for item in PRESS.get(name, [])]


@contextmanager
def offline_report(tmp_dir):
    """Patch every source; reports, charts and state are written under ``tmp_dir``."""
    from pathlib import Path

    tmp_dir = Path(tmp_dir)
    with ExitStack() as stack:
        enter = stack.enter_context
        enter(patch.dict("os.environ", {
            "WEEKLY_CLOSE_STATE_PATH": str(tmp_dir / "seen_news.json"),
            "LLM_MOCK": "1", "LLM_PROVIDER": "none", "GOOGLE_API_KEY": "", "GEMINI_API_KEY": "",
        }))
        enter(_section_patch("datetime", FixedDatetime))
        enter(_section_patch("date", FixedDate))
        enter(_section_patch("fetch_stock_data", side_effect=_stock_data))
        enter(_section_patch("fetch_index_data", side_effect=lambda symbol, days: HISTORIES.get(symbol)))
        enter(_section_patch("fetch_stock_metrics", side_effect=_metrics))
        enter(_section_patch("collect_registers", side_effect=_registers))
        enter(_section_patch("fetch_fundamentals", side_effect=lambda t: dict(FUNDAMENTALS.get(t, {}))))
        enter(_section_patch("fetch_momentum", side_effect=lambda t: MOMENTUM.get(t)))
        enter(_section_patch("fetch_ticker_news", side_effect=lambda t, max_items=5: [dict(n) for n in NEWS.get(t, [])]))
        enter(_section_patch("fetch_company_snapshot", side_effect=lambda t: dict(SNAPSHOTS.get(t, {}))))
        enter(_section_patch("fetch_company_press_releases", side_effect=_press))
        enter(_section_patch("fetch_company_page_releases", return_value=[]))
        enter(_section_patch("fetch_yahoo_press_releases", return_value=[]))
        enter(_section_patch("fetch_basic_ownership_info", side_effect=lambda t: dict(OWNERSHIP.get(t, {}))))
        enter(_section_patch("fetch_insider_transactions", side_effect=lambda t, max_items=5: INSIDERS.get(t, [])))
        enter(_section_patch("fetch_analyst_recommendations", side_effect=lambda t, max_items=5: ANALYSTS.get(t, [])))
        enter(_section_patch("fetch_earnings_calendar", side_effect=lambda t, max_items=5: CALENDAR.get(t, [])))
        enter(_section_patch("prefetch_prices"))
        enter(patch("weekly_close.us_cfo.start", return_value=None))
        enter(_section_patch("load_watchlist", side_effect=lambda: list(WATCHLIST)))
        enter(_section_patch("fetch_dividends", side_effect=lambda t: DIVIDENDS.get(t)))
        enter(_section_patch("fetch_peers", side_effect=lambda t, chosen=(), kind=None: PEERS.get(t)))
        enter(_section_patch("announced_reports", return_value={}))
        enter(_section_patch("fetch_next_report", return_value=None))
        enter(_section_patch("latest_results", return_value=None))
        enter(_section_patch("fetch_beta", side_effect=lambda t: METRICS.get(t, {}).get("beta")))
        enter(_section_patch("fetch_estimates", side_effect=lambda t: ESTIMATES.get(t)))
        enter(patch("weekly_close.rates._get_json", side_effect=_riksbank))
        enter(patch("weekly_close.world.fetch_world_closes", side_effect=_world_closes))
        enter(_section_patch(
            "plot_recent_history",
            side_effect=lambda history, ticker, days=30: f"graphs/{ticker}_last_30d.png",
        ))
        enter(_section_patch("OUTPUT_DIR", tmp_dir))
        enter(_section_patch("save_report_file"))
        yield


def seed_seen_news(tmp_dir) -> None:
    """Earlier state, so one Sweco news item and one press release are old, the others new."""
    import json
    from pathlib import Path

    state = {"version": 1, "tickers": {"SWEC-B.ST": {
        "https://example.com/b": "2026-11-29",
        "press:https://news.cision.com/sweco/r/q3": "2026-11-29",
    }}}
    (Path(tmp_dir) / "seen_news.json").write_text(json.dumps(state), encoding="utf-8")


def seed_history(tmp_dir) -> None:
    """Week 48's numbers, so Sweco's report says what changed since then."""
    import json
    from pathlib import Path

    week = {
        "version": 1, "week": 48, "week_year": 2026, "prices_as_of": "2026-11-27",
        "stocks": {
            "SWEC-B.ST": {"last_close": 150.0, "one_week": 0.01, "short_interest": 0.0087, "insider_buyers": 0,
                          "metrics": {"pe_ratio": 21.0, "operating_margin": 0.085, "momentum_12_1": -0.02}},
            "VOLV-B.ST": {"last_close": 280.0, "one_week": -0.01, "short_interest": None, "insider_buyers": 0,
                          "metrics": {"pe_ratio": 11.5, "ev_to_ebit": 9.8}},
        },
    }
    directory = Path(tmp_dir) / "history"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "2026-48.json").write_text(json.dumps(week), encoding="utf-8")


if __name__ == "__main__":
    # Regenerate tests/data/golden_report.md after an intended report change.
    import shutil
    import tempfile
    from pathlib import Path
    from unittest.mock import MagicMock

    from weekly_close.report.builder import generate_weekly_report

    target = Path(__file__).parent / "data" / "golden_report.md"
    with tempfile.TemporaryDirectory() as tmp:
        seed_seen_news(tmp)
        seed_history(tmp)
        with offline_report(tmp):
            shutil.copy(generate_weekly_report(MagicMock(), list(TICKERS), include_outlook=True), target)
    print(target)
