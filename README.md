# The Weekly Close

[![CI](https://github.com/lukaslundblad/the-weekly-close/actions/workflows/ci.yml/badge.svg)](https://github.com/lukaslundblad/the-weekly-close/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**A weekly market briefing for the stocks I follow, with a focus on Swedish equities. It takes two minutes to read and costs nothing to run.**

Following a watchlist means checking prices, press releases, insider trades and short interest across a handful of sites. The Weekly Close collects them once a week from free public sources, works out what changed, and writes one short web page.

**[Open the live demo](https://lukaslundblad.github.io/the-weekly-close/)** (built from sample data, so the prices are made up).

![The top of a weekly report: the week in four numbers, the week in two minutes, signals and coming dates](docs/images/example-report-top.png)

## What it does

- **Sums up the week:** how the watchlist did against OMXS30, what stands out, and what changed since last week.
- **Flags signals:** insider purchases, short interest, unusually large moves and financial reports.
- **Ranks and checks each stock:** a scorecard within the watchlist, and a weekly check of rules you write yourself, such as `operating_margin > 6%`.
- **Publishes itself:** a web page per week with an archive and charts, plus optional email and phone alerts.

## Engineering highlights

- **The AI's numbers have to be proven.** A figure the model reads from a financial report is kept only if the sentence it quotes is found word for word in that report. Rankings, signals and flags come from plain, tested code, and the report still completes without any AI.
- **I tested my own idea and dropped it.** A score for insider purchases, based on published research, did not pick better purchases in a [backtest on Swedish data since 2016](docs/insider-signals.md). The report shows the facts and no score.
- **Free data sources break, so the report is built for it.** There are fallbacks for sources that move, and a stock or section that fails does not take the rest down with it.

The reasoning behind every choice is in the [decisions log](docs/decisions.md).

**Stack:** Python 3.14, uv, Jinja2, SQLite, matplotlib, Gemini API (optional), GitHub Actions and Pages. Checked with unittest, ruff and mypy on Ubuntu and Windows.

## How it was built

I designed and directed this project: what it should do, the requirements, the product and technical decisions, and the review of the results. Claude Code wrote most of the code, tests and first drafts of the docs. [CLAUDE.md](CLAUDE.md) is the working agreement it follows.

## Quick start

Requires Python 3.14 and [uv](https://docs.astral.sh/uv/). No API key is needed.

```powershell
git clone https://github.com/lukaslundblad/the-weekly-close.git
cd the-weekly-close
uv sync
uv run weekly-close add VOLV-B.ST --name Volvo
uv run weekly-close report --open
```

## More

- [Setup and usage](docs/setup.md): all commands and options
- [Architecture](docs/architecture.md): data flow, diagram and testing
- [Web edition](docs/web-edition.md): the site and the Sunday workflow
- [Results day](docs/results-day.md): the email on the evening a stock reports
- [Metrics glossary](docs/metrics-glossary.md), [roadmap](docs/roadmap.md) and [changelog](CHANGELOG.md)

Personal project, not investment advice. [MIT license](LICENSE).
