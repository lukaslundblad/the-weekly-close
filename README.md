# The Weekly Close

A market briefing for a personal watchlist, with a focus on Swedish equities.

The Weekly Close collects price data, key metrics, news, ownership information, insider trades, short interest and company press releases for the stocks you follow, then writes a weekly report (web page, Markdown and a short email) with charts, a scorecard, the week's signals and an optional AI-generated outlook. You can also ask follow-up questions about the report.

> Personal project. Not investment advice.

## Example report

This is what a weekly edition looks like (week 49, 2026). The top of the page has the two-minute summary, the week's signals, world markets and Swedish rates:

![The top of a weekly report: the week in two minutes, signals this week, world markets and Swedish rates](docs/images/example-report-top.png)

Further down, every stock gets a card with its price trend, what changed since last week, its scorecard rank within the watchlist, your thesis check and its signals. "Show all metrics, news and the AI outlook" opens the full section:

![Two stock cards, Sweco and Volvo, with price sparkline, what changed, scorecard, thesis check and signals](docs/images/example-stock-cards.png)

*The screenshots are built from fixed sample data with `scripts/demo_edition.py`, not real prices. The same report as Markdown: [tests/data/golden_report.md](tests/data/golden_report.md).*

## Features

- **Watchlist** in a plain-text file, `watchlist.txt` (one ticker per line, optional name after it, and an optional thesis with a rule the report checks every week: `BRAV.ST Bravida | thesis: margin recovery; watch: operating_margin > 6%`). Add a stock by company name: the menu searches Yahoo Finance and lists Nordic listings first.
- **Market overview**: OMXS30 and S&P 500 over today / 1 week / 6 months, 14 world markets with unusual moves flagged, and a **Swedish rates** panel (policy rate, 3-month treasury bill, 2- and 10-year government bonds) from the Riksbank.
- **Per-stock section**: performance, key metrics (valuation, profitability, momentum, Piotroski F-score, net debt / EBITDA, cash measures), earnings surprise and estimate revisions, recent news, analyst notes, ownership, insider purchases and short interest from Finansinspektionen, and price charts (via [yfinance](https://github.com/ranaroussi/yfinance) and matplotlib).
- **Scorecard and signals**: every stock ranked 1 to 5 within your watchlist on Value, Quality, Momentum, Sentiment and Risk, and a **Signals this week** list of events (insider buying, big moves, new highs or lows, reports).
- **What changed**: each week's numbers are stored, and every stock lists what moved since the last stored week.
- **Sector lens** (with the AI outlook): net asset value for investment companies, loan-to-value for property companies and capital ratios for banks, read from the latest interim report with the quoted sentence.
- **Web edition**: one page per week with stock cards, an archive, interactive charts, a dashboard of every stock over all weeks and an Atom feed. `weekly-close open` opens it in your browser.
- **Email and phone push** (optional): a short HTML teaser email linking to the web edition, and an ntfy push for flagged moves.
- **Private holdings page** (optional): your positions and gains from `holdings.txt`, kept out of the report and the web edition.
- **Press release mining** (`news/cision.py`): searches Cision RSS for a company's own releases, classifies financial reports (interim reports, year-end reports, earnings, in English and Swedish), and extracts the full text from the release page, or from the PDF when `pdfminer.six` is installed.
- **AI outlook** (optional): the model receives the metrics, news and press-release text and returns a structured JSON outlook (Summary, Strengths, Risks, Outlook) that is rendered into the report. If the model is unavailable (no API key, or a 503 / high-demand error), a deterministic rule-based summary is used instead so the report still completes.
- **Beginner mode** (`--beginner`): the same report with a plain-language "What this means" note under each stock's numbers, an "i" next to every term that opens its definition on the web page, and the words used explained once at the end. Written by fixed rules from a vetted glossary, not by the language model.
- **Q&A**: ask a question and the model answers from the generated report.

## Getting started

Requires Python 3.14+.

```powershell
git clone https://github.com/lukaslundblad/the-weekly-close.git
cd the-weekly-close
uv sync                      # or: python -m pip install .
uv run weekly-close          # or, after pip install: weekly-close
```

The interactive menu lets you add or remove tickers (Yahoo Finance symbols, e.g. `VOLV-B.ST`), generate the report, and ask questions. Reports are written to `output/` (`.json`, `.md` and `.html`, charts in `output/graphs/`); `uv run weekly-close open` adds the newest one to the web edition and opens it in your browser.

The same actions work as one-off commands, for scripts and scheduled runs:

```powershell
uv run weekly-close add VOLV-B.ST --name Volvo
uv run weekly-close list
uv run weekly-close report --no-outlook             # prints the report's path
uv run weekly-close report --tickers SWEC-B.ST      # report on other tickers than the watchlist
uv run weekly-close report --beginner               # plain-language notes for someone new to stocks
uv run weekly-close report --open                   # build the report and open it in your browser
uv run weekly-close open                            # open the newest report in your browser
```

To seed a sample Swedish watchlist (writes `watchlist.txt`):

```powershell
uv run python scripts/import_watchlist.py
```

### Optional: AI features

Set a Google AI Studio (Gemini) API key in your environment:

```powershell
$env:GOOGLE_API_KEY = "<your key>"
```

Without a key, reports still generate and the AI section uses the rule-based fallback. When Gemini is busy, the request is retried once before falling back. Set `LLM_PROVIDER=none` to turn the LLM off even when a key is set, and `LLM_MOCK=1` to use a fixed sample outlook during development.

### Report files

Each report is saved three ways in `output/`, with the same name: `.json` (the data), `.md` (Markdown) and `.html` (a page for desktop reading; open it in a browser). To rebuild the HTML page, for example after changing a template:

```powershell
uv run python -m weekly_close.report.html     # newest report in output/, or pass its .json or .md
uv run python -m weekly_close.report.html --beginner   # the same page in beginner mode
```

The web edition (one page per week, an archive, sparklines and interactive charts) is built into `output/site/` with `uv run python -m weekly_close.web`; see [docs/web-edition.md](docs/web-edition.md) for the Sunday workflow and where it can be published.

### Optional: your holdings (private)

List what you own in `holdings.txt` (gitignored), one `TICKER SHARES AVERAGE_PRICE` per line, then:

```powershell
uv run python -m weekly_close.holdings     # writes output/holdings.html from the newest report
```

The page shows each position's value, gain since purchase and change this week, with totals per currency. Holdings are never written into the report data or the web edition.

### Optional: PDF extraction

```powershell
uv sync --extra pdf          # or: python -m pip install .[pdf]
```

### Optional: email the report

Send the newest report in `output/` by email (Gmail SMTP; free). Create a Gmail [app password](https://myaccount.google.com/apppasswords) first, then:

```powershell
$env:WEEKLY_CLOSE_SMTP_USER = "you@gmail.com"
$env:WEEKLY_CLOSE_SMTP_PASSWORD = "<app password>"
$env:WEEKLY_CLOSE_EMAIL_TO = "you@gmail.com"        # comma-separate several
uv run python -m weekly_close.email_delivery          # or pass a report path
uv run python -m weekly_close.email_delivery --dry-run   # write an .eml file, send nothing
```

The email is a short teaser for the phone: the two-minute summary, the at-a-glance table and what is coming up. Set `WEEKLY_CLOSE_WEB_URL` to the web edition's address (or pass `--web-url`) and it links to that week's page; without it the Markdown report and its charts are attached. `WEEKLY_CLOSE_SMTP_HOST` and `WEEKLY_CLOSE_SMTP_PORT` select another SMTP-over-SSL server.

## Project structure

All code lives in the `weekly_close` package under `src/`:

| Path (in `src/weekly_close/`) | Purpose |
|------|---------|
| `cli.py` | Interactive menu (`weekly-close` command) |
| `market_data.py` | Price history, metrics and performance (yfinance) |
| `yahoo.py` | One yfinance ticker and company-data download per stock per run |
| `company_data.py` | Company profile, ownership, insider, analyst and earnings data (yfinance) |
| `news/cision.py` | Cision RSS press release discovery, classification and text extraction |
| `news/nasdaq_stockholm.py` | Nasdaq Stockholm announcements (work in progress) |
| `llm/client.py` | Prompt building, Gemini calls, structured AI outlook and rule-based fallback |
| `report/builder.py` | Collects the week's data into one report object and draws the charts |
| `report/model.py` | The report as data, saved as JSON next to each report |
| `report/render.py` | Renders the report to Markdown and HTML with Jinja2 templates (`report/templates/`) |
| `report/scorecard.py` | Scorecard and "Signals this week" |
| `history.py` | Each week's numbers, and "What changed since week N" |
| `fundamentals.py`, `estimates.py` | Valuation, profitability, balance sheet and earnings estimate measures |
| `fi_registers.py` | Insider purchases and short interest from Finansinspektionen |
| `rates.py` | Swedish rates panel from the Riksbank |
| `sectors.py` | Sector lenses read from interim reports |
| `thesis.py` | Your thesis per stock, checked every week |
| `web/` | The web edition: week pages, archive, dashboard, Atom feed, `open` command |
| `push.py` | Optional phone push through ntfy |
| `holdings.py` | Private holdings page |
| `report/explain.py`, `report/glossary.toml` | Beginner mode: plain "what this means" lines from fixed rules, and the glossary they draw on |
| `world.py` | World markets table (indices, currencies, commodities, rates) |
| `watchlist.py` | The watchlist file and search by company name |
| `run_summary.py` | One-line summary of each run in the log: what worked, what failed |
| `storage.py` | SQLite storage for saved reports |
| `seen_news.py` | Remembers which news earlier reports showed, so new items are marked |
| `email_delivery.py` | Emails a report as a short HTML teaser over SMTP (Gmail by default) |
| `report/html.py` | Page style, and a command to rebuild a report's HTML page |
| `paths.py` | Where the database and generated output live |

Outside the package: `tests/` (unit tests), `scripts/` (seed the watchlist; `smoke_*` scripts make live network calls), `docs/` ([architecture](docs/architecture.md), [roadmap](docs/roadmap.md), [decisions](docs/decisions.md), [news miner](docs/news-miner.md), [metrics glossary](docs/metrics-glossary.md)).

## Technologies & Tools

The tools used to build the project are listed separately from the technologies the application itself runs on.

### In the application

- **Python 3.14**, packaged with `uv` (src layout, `weekly-close` command).
- **yfinance** for prices, key metrics, company data, ownership and news.
- **matplotlib** for the price charts in the report.
- **Jinja2** templates to render the report data as Markdown and HTML.
- **SQLite** (standard library) for the watchlist and saved reports.
- **Google Gemini API** (free tier) for the AI outlook and Q&A, called directly over HTTP.
- **Cision RSS** for company press releases, with **pdfminer.six** (optional) for PDF text extraction.
- **unittest** for the test suite.

### AI development tools

- **Claude Code** (Anthropic) for implementing features, writing tests, debugging, refactoring and drafting documentation.
- **ChatGPT** (OpenAI) as a sounding board for ideas and wording.

### Version control and project management

- **GitHub** for the repository, pull requests and branch protection on `main`.
- **GitHub Actions** for continuous integration: tests and a package build on every pull request.
- Planning lives in the repository itself: [roadmap](docs/roadmap.md), [decisions](docs/decisions.md) and [changelog](CHANGELOG.md).

### Hosting and deployment

- Today the application runs locally from the command line.
- Planned: a scheduled **GitHub Actions** run every Sunday morning that publishes the report to **GitHub Pages** and sends it by email (Gmail SMTP), all on free tiers (see the [roadmap](docs/roadmap.md)).

## Tests

```powershell
uv run python -m unittest discover -s tests
```

GitHub Actions runs the suite and builds the package on every pull request and on every push to `main`.

## Roadmap

See [docs/roadmap.md](docs/roadmap.md) for the plan and [CHANGELOG.md](CHANGELOG.md) for released changes. Highlights:

- Done: a web edition with stock cards, scorecard, signals, "What changed", thesis tracker, sector lenses, beginner mode, dashboard, teaser email and phone push.
- Next: choose where the web edition is published, so the Sunday run can deploy and email it.

## Development Process & Contributions

This project was built with an AI-assisted development workflow. I am responsible for the product vision, design, planning and overall direction, and I use AI tools to help with the implementation.

### My contributions

- Came up with the concept and defined what the project should achieve: a briefing that is free to run, clean to read and useful in two minutes or in fifteen.
- Designed the report's structure, features and content.
- Wrote the requirements for individual features and set the priorities on the roadmap.
- Directed the AI development process and made the product and technical decisions, recorded in [docs/decisions.md](docs/decisions.md).
- Reviewed the generated code and reports, and asked for changes and improvements.
- Managed the GitHub repository and workflow: branches, pull requests, CI and merges into `main`.
- Tested the application and identified what to improve next.

### AI contributions

- Wrote most of the application code from my specifications.
- Helped implement the data integrations (yfinance, Cision, Gemini), the report builder and the CLI.
- Wrote unit tests and set up the CI workflow.
- Helped with debugging, troubleshooting and refactoring.
- Drafted technical documentation, which I reviewed.

### Development philosophy

The project explores how AI-assisted development can speed up the path from an idea to a working application. The focus is on product thinking, communicating technical requirements clearly, developing iteratively and judging the quality of AI-generated solutions.

AI is a development tool here; the product direction, requirements and project decisions remain my responsibility.

## License

[MIT](LICENSE)
