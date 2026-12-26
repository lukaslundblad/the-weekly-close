# The Weekly Close

[![CI](https://github.com/lukaslundblad/the-weekly-close/actions/workflows/ci.yml/badge.svg)](https://github.com/lukaslundblad/the-weekly-close/actions/workflows/ci.yml)
[![Demo site](https://github.com/lukaslundblad/the-weekly-close/actions/workflows/demo-pages.yml/badge.svg)](https://lukaslundblad.github.io/the-weekly-close/)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**A calm, weekly market briefing for the stocks I follow, with a focus on Swedish equities. Useful in two minutes or in fifteen, and free to run.**

Following a watchlist means checking prices, key numbers, company press releases, insider trades and short interest across a handful of sites, and most of it is noise. The Weekly Close pulls all of that together once a week from free public sources, works out what actually changed, and writes it up as one short web page: what happened, what stands out, and every number one click away.

**[Open the live demo](https://lukaslundblad.github.io/the-weekly-close/)** (two weeks built from fixed sample data, so the prices are made up).

> Personal project. Not investment advice.

![The top of a weekly report: the week in two minutes, signals this week, world markets and Swedish rates](docs/images/example-report-top.png)

<details>
<summary>More: the stock cards</summary>

Every stock gets a card with its price trend, what changed since last week, its scorecard rank within the watchlist, a check of your own thesis and the week's signals. The full metrics, news and AI outlook fold out below.

![Two stock cards, Sweco and Volvo, with price sparkline, what changed, scorecard, thesis check and signals](docs/images/example-stock-cards.png)

</details>

## What it does

- **The week in two minutes**: index moves, how the watchlist did against OMXS30, leaders and laggards, insider cluster buys and broken theses, written by fixed rules so it is right every week.
- **Signals this week**: insider purchases, short interest moves, unusually large moves, new 52-week highs or lows and financial reports.
- **Scorecard**: every stock ranked 1 to 5 within the watchlist on Value, Quality, Momentum, Sentiment and Risk.
- **What changed**: each week's numbers are stored, and every stock lists what moved since the last stored week.
- **Thesis tracker**: write a rule next to a stock in the watchlist (`watch: operating_margin > 6%`) and the report checks it every week.
- **World markets and Swedish rates**: 14 markets with moves flagged against each market's own usual swings, and the Riksbank policy rate and government yields.
- **Optional AI outlook** (Gemini free tier): a structured per-stock outlook, plus sector figures read from interim reports, each with the sentence it was quoted from.
- **Web edition**: one page per week, an archive, interactive charts, a dashboard of every stock over all weeks and an Atom feed. Plus a short teaser email, a phone push for flagged moves and a **beginner mode** that explains every number in plain language.

## Quick start

Requires Python 3.14 and [uv](https://docs.astral.sh/uv/).

```powershell
git clone https://github.com/lukaslundblad/the-weekly-close.git
cd the-weekly-close
uv sync
uv run weekly-close add VOLV-B.ST --name Volvo
uv run weekly-close report --open        # build this week's report and open it in the browser
```

No API key is needed: without one, the AI outlook is replaced by a rule-based summary. The full guide, with the interactive menu, the AI, email, push and private holdings options, is in [docs/setup.md](docs/setup.md).

## How it works

```mermaid
flowchart LR
    S["Free sources<br/>yfinance · Cision RSS ·<br/>Finansinspektionen · Riksbank"] --> B["Report builder<br/>(stocks in parallel)"]
    W["watchlist.txt<br/>+ your theses"] --> B
    H["Last week's numbers<br/>history/YYYY-WW.json"] <--> B
    G["Gemini free tier<br/>(optional)"] --> B
    B --> R["WeeklyReport<br/>saved as JSON"]
    R --> T["Jinja2 templates"]
    T --> O["Markdown · HTML page ·<br/>web edition · email · push"]
```

The builder only collects data: every number lands in one `WeeklyReport`, saved as JSON. Templates decide wording and layout, so every output shows the same facts and a new output is just a new template. A weekly GitHub Actions workflow can build and publish the web edition on Sunday mornings. More in [docs/architecture.md](docs/architecture.md).

**Stack:** Python 3.14 · uv · yfinance · matplotlib · Jinja2 · SQLite · Gemini API over plain HTTP · plain SVG and JavaScript for the web charts (no frameworks or CDNs) · unittest · ruff · mypy · GitHub Actions and Pages.

## Engineering highlights

A few problems that shaped the design. Every choice is recorded with its reasoning in [docs/decisions.md](docs/decisions.md).

- **Not trusting the model with numbers.** Sector figures such as an investment company's net asset value are only in PDF interim reports. The LLM extracts them against a fixed JSON schema, and a figure is kept only if the sentence it quotes is found word for word in the report text. "The model said so" becomes "the report says so", which a reader can check.
- **Rules for facts, the LLM for prose.** The summary, rankings, signals and flags are computed by plain, tested code. The model only writes the outlook, and the output is requested as structured JSON. When there is no key, or Gemini is busy, a rule-based outlook takes its place so the report always completes. CI runs without a key, so that path is tested on every change.
- **Flags that mean the same thing everywhere.** A fixed 2% threshold flags oil every other week and the S&P 500 almost never. A move is flagged when it is more than 2.5 times that market's own typical move over six months, scaled to the time horizon.
- **Fragile free sources.** Finansinspektionen's short-position file moved twice, so the data is now read from the register page's table, with the file as a fallback and a live smoke script to catch the next move. Cision's search returns any release that *mentions* a company, so only the issuer whose name best matches is kept. Showing nothing beats showing another company's news.
- **Private by construction.** Your holdings never enter the report data. They are rendered only into a separate local page, so publishing the web edition can't leak them by mistake.
- **Readable for everyone.** Gains are blue and losses orange, which reads for the most common colour blindness. Beginner mode's explanations come from a vetted glossary and fixed rules rather than the LLM, so they are predictable and testable.
- **Tested end to end.** 39 test modules, plus a golden-file test that compares the whole Markdown report byte for byte against fixed offline data. CI runs on Ubuntu and Windows from locked dependencies.

## How it was built

I designed and directed this project and built it with AI-assisted development. I decided what the product should do and how it should behave, wrote the requirements, made the product and technical decisions ([decisions log](docs/decisions.md)), reviewed the results and set the priorities on the [roadmap](docs/roadmap.md). Claude Code (Anthropic) wrote most of the code, tests and first drafts of the docs from those requirements. [CLAUDE.md](CLAUDE.md) is the working agreement it follows: the rules, the workflow and how every change is checked before it reaches me. Work goes through branches, pull requests with green CI and a protected `main`. Changes are listed in the [changelog](CHANGELOG.md).

## Docs

- [Setup and usage](docs/setup.md): install, commands, AI, email, push and holdings options
- [Architecture](docs/architecture.md): data flow, report layout, design principles, testing
- [Decisions](docs/decisions.md): every product and technical decision, with why
- [Results day](docs/results-day.md): the email on the evening a stock reports
- [Insider purchases](docs/insider-signals.md): what is shown, the backtest and the daily alert
- [Web edition](docs/web-edition.md): the site, the Sunday workflow and where it can be published
- [Metrics glossary](docs/metrics-glossary.md) and [news miner](docs/news-miner.md)
- [Roadmap](docs/roadmap.md) and [changelog](CHANGELOG.md)

## License

[MIT](LICENSE)
