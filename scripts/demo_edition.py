"""Build two demo weeks from fixed offline data, for checking how the output looks.

    uv run python scripts/demo_edition.py output/demo
    uv run python -m weekly_close.web --site output/demo/site output/demo/weekly_close_*.json

Uses the test fixture (tests/report_fixture.py) plus three more stocks, so the
scorecard ranks and an investment company gets a sector lens (the AI answers
are written by hand below). Week 48's numbers differ, so "What changed" and the dashboard show
movement. Needs no network and no API key.
"""
import copy
import datetime as dt
import json
import shutil
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
import report_fixture as fx  # noqa: E402

OUT = Path(sys.argv[1])

# Two more stocks so the scorecard can rank, and an investment company for the sector lens.
fx.HISTORIES["INVE-B.ST"] = fx._history(290.0, 0.0012)
fx.HISTORIES["ATCO-A.ST"] = fx._history(180.0, 0.0002)
fx.METRICS["INVE-B.ST"] = {"pe_ratio": 8.1, "forward_pe": None, "peg_ratio": None, "eps": 38.2, "dividend_yield": 0.0152,
    "market_cap": 900_000_000_000, "beta": 1.05, "fifty_two_week_low": 230.0, "fifty_two_week_high": 312.0,
    "average_volume": 2_100_000, "currency": "SEK"}
fx.METRICS["ATCO-A.ST"] = {"pe_ratio": 29.4, "forward_pe": 27.0, "peg_ratio": 2.3, "eps": 6.2, "dividend_yield": 0.016,
    "market_cap": 870_000_000_000, "beta": 1.1, "fifty_two_week_low": 150.0, "fifty_two_week_high": 200.0,
    "average_volume": 5_000_000, "currency": "SEK"}
fx.FUNDAMENTALS["INVE-B.ST"] = {"ev_to_ebit": 7.5, "gross_profit_to_assets": 0.05, "roic": 0.06, "operating_margin": 0.55,
    "operating_margin_change": 0.02, "f_score": 6, "f_score_checks": 9, "net_debt_to_ebitda": 1.1, "interest_cover": 9.0,
    "fcf_yield": 0.02, "dividend_cover": 1.3}
fx.FUNDAMENTALS["ATCO-A.ST"] = {"ev_to_ebit": 22.0, "gross_profit_to_assets": 0.38, "roic": 0.27, "operating_margin": 0.21,
    "operating_margin_change": 0.004, "f_score": 8, "f_score_checks": 9, "net_debt_to_ebitda": 0.4, "interest_cover": 40.0,
    "fcf_yield": 0.031, "dividend_cover": 1.6}
# And a fifth, so week 48 has enough stocks for tips and week 49 can score them.
fx.HISTORIES["HEXA-B.ST"] = fx._history(110.0, -0.0003)
fx.METRICS["HEXA-B.ST"] = {**fx.METRICS["ATCO-A.ST"], "pe_ratio": 24.8, "forward_pe": 21.5, "peg_ratio": 1.9, "eps": 4.3,
    "dividend_yield": 0.013, "market_cap": 280_000_000_000, "fifty_two_week_low": 88.0, "fifty_two_week_high": 125.0}
fx.FUNDAMENTALS["HEXA-B.ST"] = {**fx.FUNDAMENTALS["ATCO-A.ST"], "ev_to_ebit": 19.0, "roic": 0.09, "operating_margin": 0.24,
    "gross_profit_to_assets": 0.2, "f_score": 6, "net_debt_to_ebitda": 1.8, "interest_cover": 8.0}
fx.SNAPSHOTS["HEXA-B.ST"] = {"name": "Hexagon AB", "sector": "Technology", "industry": "Scientific & Technical Instruments",
    "country": "Sweden", "website": "https://hexagon.com", "long_business_summary": "Sensors and software for measuring."}
fx.MOMENTUM.update({"HEXA-B.ST": -0.04, "INVE-B.ST": 0.22, "ATCO-A.ST": 0.05})
fx.SNAPSHOTS["INVE-B.ST"] = {"name": "Investor AB", "sector": "Financial Services", "industry": "Asset Management",
    "country": "Sweden", "website": "https://www.investorab.com", "long_business_summary": "Investor is an investment company."}
fx.SNAPSHOTS["ATCO-A.ST"] = {"name": "Atlas Copco AB", "sector": "Industrials", "industry": "Specialty Industrial Machinery",
    "country": "Sweden", "website": "https://www.atlascopcogroup.com", "long_business_summary": "Compressors and tools."}
REPORT_TEXT = ("Interim report January-September 2026. Adjusted net asset value amounted to SEK 1,020 bn "
               "(SEK 333 per share) on September 30, 2026. Total shareholder return was 12 percent.")
fx.PRESS["Investor AB"] = [{"title": "Investor interim report January-September 2026",
    "link": "https://news.cision.com/investor/r/q3", "pubDate": "2026-10-17T07:00:00+00:00",
    "type": "FinancialReport", "content": REPORT_TEXT}]
from weekly_close.dividends import dividends_from  # noqa: E402
fx.DIVIDENDS["INVE-B.ST"] = dividends_from(
    [(dt.date(y, m, d), a) for y, m, d, a in (
        (2023, 5, 4, 3.3), (2023, 11, 3, 1.1), (2024, 5, 8, 3.6), (2024, 11, 8, 1.2), (2025, 5, 8, 3.75),
        (2025, 11, 7, 1.45), (2026, 5, 8, 4.0), (2026, 11, 6, 1.6))], fx.NOW.date(), payout=0.41)
fx.DIVIDENDS["ATCO-A.ST"] = dividends_from(
    [(dt.date(y, m, d), a) for y, m, d, a in (
        (2024, 4, 25, 1.25), (2024, 10, 18, 1.25), (2025, 4, 30, 1.5), (2025, 10, 17, 1.5),
        (2026, 4, 29, 1.4), (2026, 10, 16, 1.4))], fx.NOW.date(), dt.date(2027, 4, 28), 0.48)
from weekly_close.report.model import BusinessYear, FirstLook, PeerCompany, PeerComparison  # noqa: E402
# Atlas Copco joins the watchlist in week 49, so that week shows a first look.
FIRST_LOOK = FirstLook(
    years=[BusinessYear(year, sales * 1e9, operating * 1e9, net * 1e9) for year, sales, operating, net in (
        (2022, 141.3, 30.2, 23.5), (2023, 172.7, 37.1, 28.0), (2024, 176.8, 38.0, 29.8), (2025, 168.4, 34.5, 26.9))],
    currency="SEK", shares_change=-0.001, price_years=5.0, price_change=0.62, worst_fall=-0.38,
    index_name="the Stockholm index", index_change=0.45)
fx.PEERS["INVE-B.ST"] = PeerComparison(
    own=PeerCompany("INVE-B.ST", "Investor AB (publ)", 8.1, None, 0.92),
    companies=[PeerCompany("INDU-C.ST", "AB Industrivärden (publ)", 6.2, None, 0.95),
               PeerCompany("LATO-B.ST", "Investment AB Latour (publ)", 30.1, None, 3.8),
               PeerCompany("LUND-B.ST", "L E Lundbergföretagen AB (publ)", 11.4, None, 1.02),
               PeerCompany("KINV-B.ST", "Kinnevik AB", None, None, 0.71)],
    basis="Swedish investment companies", kind="investment")
from weekly_close.report.model import CfoPurchase, UsCfoList  # noqa: E402
from weekly_close.watchlist import Entry  # noqa: E402
fx.WATCHLIST.extend([Entry("INVE-B.ST", "Investor AB", None, None), Entry("ATCO-A.ST", "Atlas Copco AB", None, None),
                     Entry("HEXA-B.ST", "Hexagon AB", None, None)])
TICKERS = ["SWEC-B.ST", "VOLV-B.ST", "INVE-B.ST", "ATCO-A.ST", "HEXA-B.ST", "NOPRICE.ST", "BROKEN.ST"]
LENS_ANSWER = json.dumps({"nav_per_share": {"value": 333, "quote": "Adjusted net asset value amounted to SEK 1,020 bn (SEK 333 per share) on September 30, 2026."}})


def us_purchases() -> UsCfoList:
    """Two invented American companies, so the list outside the watchlist shows."""
    link = "https://www.sec.gov/edgar/search/"
    return UsCfoList(count=2, purchases=[
        CfoPurchase("DEMOH", "Demo Harbor Foods, Inc.", "Packaged Foods", "2026-12-03", 412_500.0, 27.5, 28.1, link),
        CfoPurchase("DEMOT", "Demo Timber Corp.", "Lumber & Wood Production", "2026-12-01", 96_400.0, 12.05, 11.8, link),
    ])


def _outlook(summary: str, strengths: str, risks: str, outlook: str) -> dict[str, str]:
    return {"Summary": summary, "Strengths": strengths, "Risks": risks, "Outlook": outlook}


# Sample AI texts, in the tone the real prompt asks for and true to the numbers above.
OUTLOOKS = {
    "SWEC-B.ST": _outlook(
        "A new contract and higher sales in the latest interim report point the same way. "
        "A new finance chief is taking over just before the next results.",
        "Sales are growing and the share has climbed steadily through the year.",
        "Consultants depend on public and industrial clients keeping their projects going. "
        "A change of finance chief can bring new priorities.",
        "The next interim report shows whether the growth also reaches the margin.",
    ),
    "VOLV-B.ST": _outlook(
        "The share has drifted down as analysts trim their estimates, which is typical when truck demand cools.",
        "The valuation is low compared with the rest of the watchlist.",
        "Truck orders swing with the economy. Further estimate cuts would make the low valuation look less low.",
        "Order intake in the next report matters more than last quarter's profit.",
    ),
    "INVE-B.ST": _outlook(
        "After a strong year the share costs more than the company's holdings are worth, so buyers now pay extra for its management of them.",
        "The holdings are spread over many industries, which evens out single setbacks.",
        "A premium can turn into a discount. A broad market fall hits the holdings and the share together.",
        "Watch whether the premium to net asset value holds.",
    ),
    "ATCO-A.ST": _outlook(
        "A high-quality business at a demanding price: returns on capital are strong, "
        "but the share needs growth to keep up with its valuation.",
        "Profitability is high and debt is low.",
        "A high valuation leaves little room for a weak quarter. Industrial demand follows the economy.",
        "Orders for compressors are the first sign of which way demand is heading.",
    ),
}


def run(now: dt.datetime, tickers=None) -> str:
    """One offline report run with "now" fixed; returns the Markdown path."""
    work = OUT / "work"
    work.mkdir(parents=True, exist_ok=True)

    class FixedDatetime(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return now.replace(tzinfo=tz) if tz else now

    class FixedDate(dt.date):
        @classmethod
        def today(cls):
            return now.date()

    sp = fx._section_patch
    patches = [
        patch.dict("os.environ", {
            "WEEKLY_CLOSE_STATE_PATH": str(work / "seen_news.json"),
            "LLM_MOCK": "1", "GOOGLE_API_KEY": "", "GEMINI_API_KEY": "",
        }),
        sp("datetime", FixedDatetime),
        sp("date", FixedDate),
        sp("fetch_stock_data", side_effect=fx._stock_data),
        sp("fetch_index_data", side_effect=lambda s, days: fx.HISTORIES.get(s)),
        sp("fetch_stock_metrics", side_effect=fx._metrics),
        sp("collect_registers", side_effect=fx._registers),
        patch("weekly_close.us_cfo.start", return_value=MagicMock(**{"result.side_effect": us_purchases})),
        sp("fetch_fundamentals", side_effect=lambda t: dict(fx.FUNDAMENTALS.get(t, {}))),
        sp("fetch_momentum", side_effect=lambda t: fx.MOMENTUM.get(t)),
        sp("fetch_ticker_news", side_effect=lambda t, max_items=5: [dict(n) for n in fx.NEWS.get(t, [])]),
        sp("fetch_company_snapshot", side_effect=lambda t: dict(fx.SNAPSHOTS.get(t, {}))),
        sp("fetch_company_press_releases", side_effect=fx._press),
        sp("fetch_company_page_releases", return_value=[]),
        sp("fetch_yahoo_press_releases", return_value=[]),
        sp("fetch_basic_ownership_info", side_effect=lambda t: dict(fx.OWNERSHIP.get(t, {}))),
        sp("fetch_insider_transactions", side_effect=lambda t, max_items=5: fx.INSIDERS.get(t, [])),
        sp("fetch_analyst_recommendations", side_effect=lambda t, max_items=5: fx.ANALYSTS.get(t, [])),
        sp("fetch_earnings_calendar", side_effect=lambda t, max_items=5: fx.CALENDAR.get(t, [])),
        sp("prefetch_prices"),
        sp("load_watchlist", side_effect=lambda: list(fx.WATCHLIST)),
        sp("fetch_dividends", side_effect=lambda t: fx.DIVIDENDS.get(t)),
        sp("fetch_peers", side_effect=lambda t, chosen=(), kind=None: fx.PEERS.get(t)),
        sp("announced_reports", return_value={}),
        sp("fetch_first_look", return_value=FIRST_LOOK),
        sp("fetch_next_report", return_value=None),
        sp("latest_results", return_value=None),
        sp("fetch_beta", side_effect=lambda t: fx.METRICS.get(t, {}).get("beta")),
        sp("fetch_estimates", side_effect=lambda t: fx.ESTIMATES.get(t)),
        patch("weekly_close.rates._get_json", side_effect=fx._riksbank),
        patch("weekly_close.world.fetch_world_closes", side_effect=fx._world_closes),
        patch("weekly_close.sectors.is_llm_enabled", return_value=True),
        patch("weekly_close.sectors._complete", return_value=LENS_ANSWER),
        sp("generate_ai_outlook", side_effect=lambda ticker, *args, **kwargs: dict(OUTLOOKS.get(ticker) or _outlook("", "", "", ""))),
        sp("OUTPUT_DIR", OUT),
        sp("save_report_file"),
    ]
    with ExitStack() as stack:
        for item in patches:
            stack.enter_context(item)
        from weekly_close.report.builder import generate_weekly_report

        return generate_weekly_report(MagicMock(), list(tickers or TICKERS), include_outlook=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    saved = copy.deepcopy((fx.METRICS, fx.FUNDAMENTALS, fx.MOMENTUM, fx.HISTORIES))
    # Week 48: other prices and numbers, so week 49 has something to compare with.
    fx.METRICS["SWEC-B.ST"]["pe_ratio"] = 21.0
    fx.METRICS["VOLV-B.ST"]["pe_ratio"] = 13.0
    fx.FUNDAMENTALS["SWEC-B.ST"]["operating_margin"] = 0.080
    fx.FUNDAMENTALS["ATCO-A.ST"]["roic"] = 0.25
    fx.MOMENTUM["SWEC-B.ST"] = -0.02
    fx.MOMENTUM["INVE-B.ST"] = 0.15
    for ticker, factor in {"SWEC-B.ST": 0.95, "VOLV-B.ST": 1.04, "INVE-B.ST": 0.97, "ATCO-A.ST": 1.01}.items():
        history = fx.HISTORIES[ticker].copy()
        history["Close"] = history["Close"] * factor
        fx.HISTORIES[ticker] = history
    print(run(dt.datetime(2026, 11, 29, 7, 30), [t for t in TICKERS if t != "ATCO-A.ST"]))
    for current, original in zip((fx.METRICS, fx.FUNDAMENTALS, fx.MOMENTUM, fx.HISTORIES), saved, strict=True):
        current.clear()
        current.update(original)
    print(run(fx.NOW))
    shutil.copytree(REPO / "output" / "graphs", OUT / "graphs", dirs_exist_ok=True)


if __name__ == "__main__":
    main()
