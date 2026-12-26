"""The report as data: what a run found, before any of it is turned into text.

`collect_report` (in ``builder.py``) fills a `WeeklyReport`; the renderers in
``render.py`` turn it into Markdown and HTML, and it is saved next to them as
JSON. A new output (web edition, HTML email, beginner mode) is one more
renderer over the same data, with no re-parsing of Markdown.

Conventions: changes and ratios are **fractions** (0.02 = 2%), amounts are
in the stock's ``currency``, dates are ISO strings, and a missing value is
``None``. Short sentences that are already worded by pure functions (the
two-minute summary, price context) are kept as text, with Markdown emphasis.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, get_args, get_origin, get_type_hints

SCHEMA_VERSION = 1


# A loss of more than ten times the sales means there is hardly any business to have a margin on:
# Flat Capital, which invests in other companies, got -1,952,760%.
LEAST_MARGIN = -10.0


@dataclass
class Performance:
    today: float | None = None
    one_week: float | None = None
    six_months: float | None = None
    this_year: float | None = None  # None until the year's first close, and for a stock listed during it


@dataclass
class IndexSnapshot:
    label: str  # "Sweden"
    name: str  # "OMXS30"
    symbol: str | None = None  # the Yahoo symbol that had data, e.g. "^OMX"
    performance: Performance | None = None  # None: no data
    chart: str | None = None


@dataclass
class WorldMove:
    name: str
    symbol: str
    change_kind: str  # "percent", or "points" for yields (shown in basis points)
    unit: str
    last: float
    day: float | None
    week: float | None
    day_ratio: float | None
    week_ratio: float | None


@dataclass
class WorldMarkets:
    moves: list[WorldMove] = field(default_factory=list)
    standouts: list[str] = field(default_factory=list)  # symbols, biggest weekly move first
    missing: list[str] = field(default_factory=list)  # market names without data
    threshold: float = 2.5
    failed: bool = False  # the whole section could not be built


@dataclass
class RateRow:
    name: str  # "Riksbank policy rate"
    value: float  # a fraction: 0.0175 = 1.75%
    week_change: float | None  # a fraction; shown in basis points
    as_of: str  # ISO date of the latest observation


@dataclass
class RatesPanel:
    """Swedish rates from the Riksbank (``rates.py``)."""

    rows: list[RateRow] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # series without data
    failed: bool = False  # no series could be fetched


@dataclass
class Event:
    day: str  # ISO date
    ticker: str
    what: str  # "reports results", "goes ex-dividend"


@dataclass
class OverviewRow:
    ticker: str
    last: float
    currency: str | None
    one_week: float | None
    six_months: float | None
    # Daily closes over the same six months, oldest first: the sparkline and
    # the web edition's interactive chart. Empty in reports saved before them.
    dates: list[str] = field(default_factory=list)  # ISO dates
    closes: list[float] = field(default_factory=list)


@dataclass
class Metrics:
    pe_ratio: float | None = None
    forward_pe: float | None = None
    peg_ratio: float | None = None
    eps: float | None = None
    dividend_yield: float | None = None
    market_cap: float | None = None
    beta: float | None = None
    fifty_two_week_low: float | None = None
    fifty_two_week_high: float | None = None
    average_volume: float | None = None
    volatility: float | None = None  # 6 months, yearly rate
    max_drawdown: float | None = None  # 6 months, negative fraction
    momentum_12_1: float | None = None  # change from 12 months ago to 1 month ago
    ev_to_ebit: float | None = None  # enterprise value / EBIT (last 12 months, else last year)
    gross_profit_to_assets: float | None = None  # last year
    roic: float | None = None  # return on invested capital, last year
    operating_margin: float | None = None  # last year
    operating_margin_change: float | None = None  # on the year before, as a fraction (0.012 = 1.2 pp)
    f_score: int | None = None  # Piotroski F-score: checks passed
    f_score_checks: int | None = None  # checks that could be made (9 when every line was there)
    net_debt_to_ebitda: float | None = None  # negative: more cash than debt
    interest_cover: float | None = None  # EBIT / interest expense
    fcf_yield: float | None = None  # free cash flow / market cap
    dividend_cover: float | None = None  # free cash flow / dividends paid


@dataclass
class NewsItem:
    title: str
    publisher: str
    link: str
    is_new: bool = False


@dataclass
class PressRelease:
    day: str  # ISO date
    title: str
    link: str | None
    financial_report: bool = False
    is_new: bool = False


@dataclass
class Company:
    facts: list[str] = field(default_factory=list)  # sector, industry, country, website
    summary: str | None = None  # first sentence of the business description


@dataclass
class Ownership:
    institutions: float | None = None
    insiders: float | None = None
    major_holders: str | None = None


@dataclass
class InsiderTrade:
    owner: str
    transaction: str
    shares: str
    value: str


@dataclass
class InsiderPurchase:
    """One purchase of shares by an insider, as the register or exchange published it."""

    day: str  # trade date, ISO
    person: str
    role: str
    shares: float
    price: float | None
    currency: str | None
    value: float | None  # shares x price, in ``currency``
    published: str | None = None  # when it was published, ISO; None: older reports
    related: bool = False  # bought by a relative or company of the insider


@dataclass
class InsiderBuying:
    purchases: list[InsiderPurchase] = field(default_factory=list)  # newest first
    people: int = 0  # different insiders who bought in the window
    cluster: bool = False  # several insiders bought
    window_days: int = 30
    count: int = 0  # purchases in the window; ``purchases`` holds the newest
    value_sek: float | None = None  # what they add up to, roughly converted; None: no prices
    top_role: str = ""  # "CFO", "CEO", "Deputy CEO" or "Chair" if one of them bought
    below_high: float | None = None  # how far the price is below its 52-week high, a fraction
    since_published: float | None = None  # price change since the first of them was published
    is_new: bool = True  # one of them was published in the last seven days
    source: str = "Finansinspektionen"

    @property
    def new_cluster(self) -> bool:
        """Several insiders bought and at least one purchase is this week's news."""
        return self.cluster and self.is_new


@dataclass
class CfoPurchase:
    """An American company whose CFO bought its shares; amounts in USD."""

    ticker: str
    company: str
    business: str  # the industry, "" when unknown
    day: str  # the newest trade, ISO
    value: float  # all the week's purchases together
    paid: float  # average price per share
    price: float  # last close
    link: str  # the filing at the SEC


@dataclass
class UsCfoList:
    """American companies outside the watchlist whose CFO bought shares this week."""

    purchases: list[CfoPurchase] = field(default_factory=list)  # largest first
    count: int = 0  # all of them; ``purchases`` holds the largest
    failed: bool = False  # not read this week: none is then unknown
    incomplete: bool = False  # some filings or prices could not be read


@dataclass
class ShortInterest:
    """Total reported short positions (0.1% or more), from Finansinspektionen."""

    percent: float | None  # fraction of the shares; None: below 0.1% now
    as_of: str | None  # date of the latest reported position, ISO
    change: float | None = None  # on last week, as a fraction (0.012 = 1.2 pp); None: no earlier run


@dataclass
class AnalystRatings:
    buy: int
    hold: int
    sell: int

    @property
    def total(self) -> int:
        return self.buy + self.hold + self.sell


@dataclass
class Outlook:
    summary: str = ""
    strengths: str = ""
    risks: str = ""
    outlook: str = ""

    @property
    def rule_based(self) -> bool:
        """Written by the fallback rules (``llm/client.py``) because no model answered."""
        return self.summary.startswith("Automated fallback outlook")


@dataclass
class Score:
    """One scorecard row: where the stock ranks in the watchlist, 1 to 5 (``report/scorecard.py``)."""

    name: str  # "Value", "Quality", "Momentum", "Sentiment", "Risk"
    value: int | None = None  # None: too few stocks with data to rank
    previous: int | None = None  # the score in the newest earlier stored week, if any


@dataclass
class ThesisCheck:
    text: str  # "operating margin 9.1% (rule: > 6.0%)"
    holds: bool | None  # None: the number is missing


@dataclass
class Thesis:
    """The user's own thesis for a stock and this week's check of its rule (``thesis.py``)."""

    text: str | None = None  # "margin recovery"
    watch: str | None = None  # the rule as written: "operating_margin > 6%"
    checks: list[ThesisCheck] = field(default_factory=list)
    holds: bool | None = None  # None: no rule, or a number is missing
    note: str | None = None  # set when the rule could not be read


@dataclass
class EarningsSurprise:
    quarter: str  # ISO date of the quarter's report
    actual: float  # EPS
    estimate: float  # analysts' average EPS estimate
    surprise: float | None  # (actual - estimate) / |estimate|, a fraction
    own: float | None = None  # EPS as the company states it, when analysts count differently


@dataclass
class EstimateRevisions:
    period: str  # "this year" or "next quarter"
    up_30d: int = 0  # analysts who raised their EPS estimate in the last 30 days
    down_30d: int = 0  # ... and who cut it
    change_90d: float | None = None  # change in the average estimate over 90 days, a fraction


@dataclass
class Estimates:
    """Earnings surprise and estimate revisions from Yahoo (``estimates.py``)."""

    surprise: EarningsSurprise | None = None
    revisions: EstimateRevisions | None = None


@dataclass
class ComingReport:
    """What is known before a quarterly report: the day, and the analysts' estimates for the quarter."""

    day: str  # ISO
    eps: float | None = None
    eps_year_ago: float | None = None
    revenue: float | None = None
    revenue_year_ago: float | None = None


@dataclass
class DividendYear:
    year: int
    amount: float  # per share, the year's ordinary payments together
    payments: int = 1
    extra: float = 0.0  # a one-off payment on top, not in ``amount``


@dataclass
class Dividends:
    """Dividends per share from Yahoo (``dividends.py``), in the stock's currency, by ex-dividend date."""

    years: list[DividendYear] = field(default_factory=list)  # finished years, oldest first; empty: pays none
    this_year: float | None = None  # paid so far, while the current year is not finished
    last_day: str | None = None  # the latest ex-dividend day, ISO
    last_amount: float | None = None
    next_day: str | None = None  # the next one when it has been announced, ISO
    months: list[int] = field(default_factory=list)  # months of the latest finished year's ex-dividend days
    payout: float | None = None  # dividends / earnings, a fraction
    buybacks: float | None = None  # own shares bought in the latest financial year, less new ones, / market value
    buybacks_year: int | None = None
    reports_in: str | None = None  # the accounts' currency when it isn't the share's


@dataclass
class BusinessYear:
    year: int  # the financial year's last month falls in it
    sales: float | None = None
    operating_profit: float | None = None
    net_profit: float | None = None


@dataclass
class FirstLook:
    """The last years of a stock that is new on the watchlist (``first_look.py``)."""

    years: list[BusinessYear] = field(default_factory=list)  # oldest first
    currency: str | None = None  # of the yearly numbers
    shares_change: float | None = None  # a fraction, over those years; None: unknown, or split since
    price_years: float | None = None
    price_change: float | None = None  # a fraction, with dividends
    worst_fall: float | None = None  # a negative fraction, from an earlier high
    index_name: str | None = None
    index_change: float | None = None
    index_dividends: bool = False  # whether the index counts its companies' dividends


@dataclass
class PeerCompany:
    """One company's numbers for the comparison, all from the same Yahoo fields (``peers.py``)."""

    ticker: str
    name: str
    pe_ratio: float | None = None
    ev_to_ebitda: float | None = None
    price_to_book: float | None = None
    operating_margin: float | None = None  # a fraction, last 12 months
    sales_growth: float | None = None  # a fraction, latest quarter on the same one last year
    return_on_equity: float | None = None  # a fraction


@dataclass
class PeerComparison:
    """The stock next to similar companies."""

    own: PeerCompany
    companies: list[PeerCompany] = field(default_factory=list)
    basis: str = ""  # what makes them similar: "car makers", "your own choice"
    kind: str = ""  # "investment", "financial" or other: which numbers are worth comparing


@dataclass
class LensFigure:
    key: str  # "nav_per_share", "loan_to_value", ...
    label: str
    unit: str  # "currency", "percent" (value is a fraction) or "times"
    value: float
    quote: str  # the report's own sentence the value came from


@dataclass
class SectorLens:
    """Sector headline numbers read from the latest financial report (``sectors.py``)."""

    kind: str  # "investment", "property" or "bank"
    source_title: str
    source_day: str  # ISO date of the report's release
    figures: list[LensFigure] = field(default_factory=list)
    price_to_nav: float | None = None  # negative: discount to NAV


@dataclass
class Split:
    day: str  # the first day the share trades in its new form, ISO
    ratio: float  # new shares per old one: 4.0, or 0.1 for ten old shares into one


@dataclass
class StockSnapshot:
    ticker: str
    name: str | None = None  # company name from Yahoo, e.g. "Sweco AB (publ)"
    # Set when the section could not be built: "no_prices", or the error's type name.
    error: str | None = None
    currency: str | None = None
    last_close: float | None = None
    performance: Performance = field(default_factory=Performance)
    context: list[str] = field(default_factory=list)
    chart: str | None = None
    metrics: Metrics = field(default_factory=Metrics)
    news: list[NewsItem] = field(default_factory=list)
    press_releases: list[PressRelease] = field(default_factory=list)
    # Set when only an older release exists: "Nothing in the last 30 days."
    press_note: str | None = None
    company: Company = field(default_factory=Company)
    ownership: Ownership | None = None
    insider_trades: list[InsiderTrade] = field(default_factory=list)
    insider_buying: InsiderBuying | None = None  # None: no purchases, or the register was unavailable
    short_interest: ShortInterest | None = None
    analysts: AnalystRatings | None = None
    earnings: list[str] = field(default_factory=list)
    estimates: Estimates | None = None  # None: Yahoo has no surprise or revision data
    coming_report: ComingReport | None = None  # kept in the history, so next week can compare with it
    results: str | None = None  # the past week's quarterly report in sentences; None: no report
    first_look: FirstLook | None = None  # None: not new on the watchlist
    dividends: Dividends | None = None  # None: not known; without years: the company pays none
    outlook_requested: bool = False
    outlook: Outlook | None = None  # None with outlook_requested: unavailable
    # Sentences on the numbers that moved since an earlier stored week (``history.py``).
    changes: list[str] = field(default_factory=list)
    changes_since: str | None = None  # "week 48": the week compared with; None: no earlier week
    scorecard: list[Score] = field(default_factory=list)  # empty: no prices, or reports before the scorecard
    signals: list[str] = field(default_factory=list)  # this week's events, plain sentences
    thesis: Thesis | None = None  # None: no thesis in the watchlist
    split: Split | None = None  # a share split in the last 60 days
    peers: PeerComparison | None = None  # None: too few similar companies with numbers
    sector_lens: SectorLens | None = None  # investment companies, property companies and banks only

    @property
    def has_prices(self) -> bool:
        return self.error is None


@dataclass
class YearStock:
    """One stock's year (``report/year.py``). Changes include dividends."""

    ticker: str
    currency: str | None = None
    change: float | None = None  # None: no prices for the whole year
    best_week: float | None = None
    best_week_end: str | None = None  # that week's last trading day, ISO
    worst_week: float | None = None
    worst_week_end: str | None = None
    dividends: float | None = None  # per share, by ex-dividend day


@dataclass
class YearReview:
    """The look back at a finished year, in the first report of the next one."""

    year: int
    stocks: list[YearStock] = field(default_factory=list)  # best first
    index_name: str | None = None
    index_change: float | None = None  # without dividends


@dataclass
class Tip:
    """One buy or sell tip for the coming week (``report/tips.py``)."""

    ticker: str
    call: str  # "buy" or "sell"
    name: str | None = None  # kept, so a stock that has left the list can still be named
    price: float | None = None  # the close it was given at
    currency: str | None = None
    reasons: list[str] = field(default_factory=list)


@dataclass
class TipResult:
    ticker: str
    call: str
    name: str | None = None
    change: float | None = None  # since the tip, dividends included; None: no prices
    right: bool | None = None  # a buy did better than the list, or a sell worse


@dataclass
class TipsResult:
    """How the previous edition's tips did until this one."""

    week: int  # the edition that gave the tips
    week_year: int
    rule: int  # its ``RULE_VERSION``
    since: str  # price dates, ISO
    until: str
    tips: list[TipResult] = field(default_factory=list)
    list_change: float | None = None  # the average of every stock on that edition's list
    index_change: float | None = None  # OMXS30, without dividends

    def average(self, call: str) -> float | None:
        changes = [tip.change for tip in self.tips if tip.call == call and tip.change is not None]
        return sum(changes) / len(changes) if changes else None


@dataclass
class WeeklyReport:
    generated: str  # "YYYY-MM-DD HH:MM:SS", local time
    week: int
    week_year: int
    prices_as_of: str  # ISO date of the last trading day
    week_summary: list[str] = field(default_factory=list)
    year: YearReview | None = None  # only in the first report of a new year
    world: WorldMarkets = field(default_factory=WorldMarkets)
    rates: RatesPanel | None = None  # None: reports from before the rates panel
    indexes: list[IndexSnapshot] = field(default_factory=list)
    indexes_failed: bool = False
    coming_up: list[Event] = field(default_factory=list)
    coming_up_days: int = 14
    overview: list[OverviewRow] = field(default_factory=list)
    overview_missing: list[str] = field(default_factory=list)
    stocks: list[StockSnapshot] = field(default_factory=list)
    tips: list[Tip] = field(default_factory=list)  # empty: too few stocks, or reports before the tips
    tips_rule: int = 0  # ``RULE_VERSION`` of the rule that gave them
    tips_result: TipsResult | None = None  # None: no earlier tips, or no trading since
    insiders_failed: bool = False  # the insider register did not answer: no purchases is then unknown, not none
    us_cfo: UsCfoList | None = None  # None: not set up
    # What could not be fetched or read this run, for the reader: "Coming up", "ABC.ST: news".
    problems: list[str] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=1) + "\n"

    @classmethod
    def from_json(cls, text: str) -> WeeklyReport:
        return _from_dict(cls, json.loads(text))

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.write_text(self.to_json(), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> WeeklyReport:
        return cls.from_json(Path(path).read_text(encoding="utf-8"))


def _from_dict(cls, data: dict[str, Any]):
    """Rebuild nested dataclasses from ``asdict`` output; unknown keys are ignored."""
    hints = get_type_hints(cls)
    kwargs = {}
    for item in fields(cls):
        if item.name in data:
            kwargs[item.name] = _convert(hints[item.name], data[item.name])
    return cls(**kwargs)


def _convert(hint, value):
    if value is None:
        return None
    if is_dataclass(hint):
        return _from_dict(hint, value)
    origin = get_origin(hint)
    args = [arg for arg in get_args(hint) if arg is not type(None)]
    if origin is list and args:
        return [_convert(args[0], item) for item in value]
    if args and origin is not list:
        # Optional[X] / X | None
        return _convert(args[0], value)
    return value
