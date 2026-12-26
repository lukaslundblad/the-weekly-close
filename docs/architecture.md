# Architecture

How a weekly report is put together, and the principles behind the design. For the reasoning behind individual choices see [decisions](decisions.md); for what's planned see the [roadmap](roadmap.md).

## Data flow

```mermaid
flowchart LR
    subgraph Sources["Free data sources"]
        YF["yfinance<br/>prices, metrics, profile,<br/>ownership, calendar"]
        CI["Cision RSS<br/>press releases"]
        FI["Finansinspektionen<br/>insider trades,<br/>short positions"]
        RB["Riksbank SWEA API<br/>Swedish rates"]
        GM["Gemini free tier<br/>(optional)"]
    end

    WL["watchlist.txt"] --> CLI["cli.py<br/>menu or<br/>weekly-close report"]
    CLI --> B["report/builder.py"]

    YF --> YC["yahoo.py<br/>(one Ticker and .info<br/>per symbol per run)"]
    YC --> MD["market_data.py<br/>(history cache)"]
    YF --> WD["world.py<br/>14 world markets"]
    YC --> CD["company_data.py"]
    YC --> FU["fundamentals.py<br/>EV/EBIT, ROIC, margins,<br/>F-score, cash, momentum"]
    YC --> ES["estimates.py<br/>earnings surprise,<br/>revisions"]
    RB --> RT["rates.py"]
    CI --> NW["news/cision.py"]
    FI --> FR["fi_registers.py<br/>short_interest.json"]

    MD --> B
    WD --> B
    CD --> B
    FU --> B
    ES --> B
    RT --> B
    WL --> TH["thesis.py<br/>your rule per stock"]
    TH --> B
    HI["history.py<br/>history/YYYY-WW.json"] <--> B
    B --> SC["report/scorecard.py<br/>scorecard, signals"]
    B --> SL["sectors.py<br/>sector lens"]
    SL --> LLM
    NW --> B
    FR --> B
    SN["seen_news.py<br/>seen_news.json"] <--> B
    B --> SUM["report/summary.py<br/>week in two minutes"]
    B --> CTX["report/context.py<br/>52-week range, volume"]
    B --> LLM["llm/client.py"]
    GM --> LLM

    B --> WR["WeeklyReport<br/>(report/model.py)<br/>output/weekly_close_*.json"]
    WR --> R["report/render.py<br/>Jinja2 templates"]
    R --> MDR["weekly_close_*.md<br/>+ charts"]
    R --> HTML["weekly_close_*.html"]
    WR --> WEB["web/site.py<br/>week pages, archive,<br/>dashboard, feed.xml"]
    WR --> EM["email_delivery.py<br/>teaser email, Gmail SMTP"]
    WR --> PU["push.py<br/>ntfy phone push"]
    WR --> HO["holdings.py<br/>private holdings page"]
```

## Report layout

1. **The week in two minutes**: index moves, how many watchlist stocks rose, best and worst week, how many beat OMXS30, six-month leader and laggard, cluster buys and broken theses.
2. **Signals this week**: events per stock (insider purchases, short interest moves, unusually large moves, new highs or lows, reports).
3. **World markets** and **Swedish rates**: 14 indexes, currencies, commodities and rates, with moves that are unusual for that market flagged; the Riksbank policy rate, 3-month treasury bill and government bond yields.
4. **Index summary** and **Coming up**: OMXS30 and S&P 500 with charts; reports and dividends in the next 14 days.
5. **Watchlist at a glance**: one table, best week first, with six-month sparklines; and one with each stock's dividend, its trend and when it is paid.
6. **One section per stock** (a card on the web edition): a first look at its last years the week it is new, what changed since the last stored week, scorecard, your thesis, similar companies, sector lens, performance and chart, price context, metrics, earnings and estimates, dividends and buybacks, news (new items first), press releases, company profile, ownership, insider purchases and short interest, analyst ratings, earnings calendar and an AI outlook. Beginner mode adds "What this means" lines and a word list.

## Design principles

- **Free to run.** Every source has a free tier: yfinance, Cision's public RSS, Gemini's free tier, Gmail SMTP, GitHub Actions. Nothing here costs money.
- **One failure never costs the whole report.** Each stock section and each overview section is built in isolation; a failing source leaves a one-line note or drops that section, and the rest completes. Without an API key, or when Gemini is busy, a rule-based outlook takes the AI's place.
- **Rules for facts, the LLM for prose.** Numbers, rankings and flags (the two-minute summary, unusual moves and volume) are computed, so they are always right. The LLM only writes the per-stock outlook, from numbers it is given with their units, and the prompt tells it not to give investment advice.
- **Relative, not absolute, thresholds.** A 2% move is noise for the VIX and news for gold, so world markets are flagged against their own volatility, and volume against the stock's own usual level.
- **State as plain files.** The watchlist (`watchlist.txt`, with any theses), the seen-news memory (`seen_news.json`), last week's short interest and the weekly history (`history/YYYY-WW.json`) are small text files, so a scheduled cloud run that starts from a fresh checkout can carry them; the local SQLite database only keeps report history.
- **Data first, then words.** The builder only collects: every number lands in a `WeeklyReport` (saved as JSON). Templates decide wording and layout, so the Markdown, the HTML page and future outputs (HTML email, beginner mode, a web edition) show the same facts without re-parsing text.
- **Fetch once, in parallel.** Price histories and each stock's `.info` are cached for the run, so sections share one download and show identical numbers. Stocks are fetched four at a time; sections are still assembled in watchlist order.

## Testing

- `unittest`, no network assertions and no API key: CI has neither. Formatting and wording live in pure functions (`report/summary.py`, `report/context.py`) that are tested with fixed numbers.
- External services are replaced at their boundary: `yf.Ticker` in data tests, an SMTP factory in email tests, the Gemini call in LLM tests.
- The Markdown report is compared byte for byte with a golden file built from fixed offline data (`tests/report_fixture.py`); `scripts/demo_edition.py` builds two demo weeks from the same data to look at every output.
- CI runs the tests on Linux and Windows from the locked dependency versions, plus ruff for likely bugs and a non-blocking mypy check. `scripts/smoke_*.py` are manual checks against the live sources.
