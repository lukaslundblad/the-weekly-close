# Architecture

How a weekly report is put together, and the principles behind the design. For the reasoning behind individual choices see [decisions](decisions.md); for what's planned see the [roadmap](roadmap.md).

## Data flow

```mermaid
flowchart LR
    subgraph Sources["Free data sources"]
        YF["yfinance<br/>prices, metrics, profile,<br/>ownership, calendar"]
        CI["Cision RSS<br/>press releases"]
        FI["Finansinspektionen<br/>insider trades,<br/>short positions"]
        GM["Gemini free tier<br/>(optional)"]
    end

    WL["watchlist.txt"] --> CLI["cli.py<br/>menu or<br/>weekly-close report"]
    CLI --> B["report/builder.py"]

    YF --> YC["yahoo.py<br/>(one Ticker and .info<br/>per symbol per run)"]
    YC --> MD["market_data.py<br/>(history cache)"]
    YF --> WD["world.py<br/>14 world markets"]
    YC --> CD["company_data.py"]
    YC --> FU["fundamentals.py<br/>EV/EBIT, ROIC, margins,<br/>12-1 momentum"]
    CI --> NW["news/cision.py"]
    FI --> FR["fi_registers.py<br/>short_interest.json"]

    MD --> B
    WD --> B
    CD --> B
    FU --> B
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
    MDR --> EM["email_delivery.py<br/>Gmail SMTP"]
```

## Report layout

1. **The week in two minutes**: index moves, how many watchlist stocks rose, best and worst week, how many beat OMXS30, six-month leader and laggard.
2. **World markets**: 14 indexes, currencies, commodities and rates; moves that are unusual for that market are flagged.
3. **Index summary**: OMXS30 and S&P 500 with charts.
4. **Watchlist at a glance**: one table, best week first, linked to each stock.
5. **One section per stock**: performance and chart, price context, metrics, news (new items first), the company's own press releases, company profile, ownership, insider activity, insider purchases and short interest (from Finansinspektionen), analyst ratings, earnings calendar and an AI outlook.

## Design principles

- **Free to run.** Every source has a free tier: yfinance, Cision's public RSS, Gemini's free tier, Gmail SMTP, GitHub Actions. Nothing here costs money.
- **One failure never costs the whole report.** Each stock section and each overview section is built in isolation; a failing source leaves a one-line note or drops that section, and the rest completes. Without an API key, or when Gemini is busy, a rule-based outlook takes the AI's place.
- **Rules for facts, the LLM for prose.** Numbers, rankings and flags (the two-minute summary, unusual moves and volume) are computed, so they are always right. The LLM only writes the per-stock outlook, from numbers it is given with their units, and the prompt tells it not to give investment advice.
- **Relative, not absolute, thresholds.** A 2% move is noise for the VIX and news for gold, so world markets are flagged against their own volatility, and volume against the stock's own usual level.
- **State as plain files.** The watchlist (`watchlist.txt`) and the seen-news memory (`seen_news.json`) are small text files, so a scheduled cloud run that starts from a fresh checkout can carry them; the local SQLite database only keeps report history.
- **Data first, then words.** The builder only collects: every number lands in a `WeeklyReport` (saved as JSON). Templates decide wording and layout, so the Markdown, the HTML page and future outputs (HTML email, beginner mode, a web edition) show the same facts without re-parsing text.
- **Fetch once, in parallel.** Price histories and each stock's `.info` are cached for the run, so sections share one download and show identical numbers. Stocks are fetched four at a time; sections are still assembled in watchlist order.

## Testing

- `unittest`, no network assertions and no API key: CI has neither. Formatting and wording live in pure functions (`report/summary.py`, `report/context.py`) that are tested with fixed numbers.
- External services are replaced at their boundary: `yf.Ticker` in data tests, an SMTP factory in email tests, the Gemini call in LLM tests.
- CI runs the tests on Linux and Windows from the locked dependency versions, plus ruff for likely bugs. `scripts/smoke_*.py` are manual checks against the live sources.
