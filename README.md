# The Weekly Close

A market briefing for a personal watchlist, with a focus on Swedish equities.

The Weekly Close collects price data, key metrics, news, ownership information and company press releases for the stocks you follow, then writes a Markdown report with charts and an optional AI-generated outlook. You can also ask follow-up questions about the report.

> Personal project. Not investment advice.

## Features

- **Watchlist** stored in SQLite (`bot_data.db`, created on first run).
- **Market overview**: OMXS30 and S&P 500 over today / 1 week / 6 months.
- **Per-stock section**: performance, key metrics, recent news, analyst notes, ownership, insider activity and price charts (via [yfinance](https://github.com/ranaroussi/yfinance) and matplotlib).
- **Press release mining** (`news/cision.py`): searches Cision RSS for a company's own releases, classifies financial reports (interim reports, year-end reports, earnings, in English and Swedish), and extracts the full text from the release page, or from the PDF when `pdfminer.six` is installed.
- **AI forecast** (optional): the model receives the metrics, news and press-release text and returns a structured JSON forecast (Summary, Strengths, Risks, Outlook) that is rendered into the report. If the model is unavailable (no API key, or a 503 / high-demand error), a deterministic rule-based summary is used instead so the report still completes.
- **Q&A**: ask a question and the model answers from the generated report.

## Getting started

Requires Python 3.14+.

```powershell
git clone https://github.com/lukaslundblad/the-weekly-close.git
cd the-weekly-close
uv sync                      # or: python -m pip install .
uv run weekly-close          # or, after pip install: weekly-close
```

The interactive menu lets you add or remove tickers (Yahoo Finance symbols, e.g. `VOLV-B.ST`), generate the daily report, and ask questions. Reports are written to `output/` as Markdown with charts in `output/graphs/`.

To seed a sample Swedish watchlist:

```powershell
uv run python scripts/import_watchlist.py
```

### Optional: AI features

Set a Google AI Studio (Gemini) API key in your environment:

```powershell
$env:GOOGLE_API_KEY = "<your key>"
```

Without a key, reports still generate and the AI section uses the rule-based fallback. Set `LLM_MOCK=1` to use a fixed sample forecast during development.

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

The email has the report as plain text, with the Markdown file and its charts attached. `WEEKLY_CLOSE_SMTP_HOST` and `WEEKLY_CLOSE_SMTP_PORT` select another SMTP-over-SSL server.

## Project structure

All code lives in the `weekly_close` package under `src/`:

| Path (in `src/weekly_close/`) | Purpose |
|------|---------|
| `cli.py` | Interactive menu (`weekly-close` command) |
| `market_data.py` | Price history, metrics and performance (yfinance) |
| `company_data.py` | Company profile, ownership, insider, analyst and earnings data (yfinance) |
| `news/cision.py` | Cision RSS press release discovery, classification and text extraction |
| `news/nasdaq_stockholm.py` | Nasdaq Stockholm announcements (work in progress) |
| `llm/client.py` | Prompt building, Gemini calls, structured forecast and fallback |
| `report/builder.py` | Builds the Markdown report and charts |
| `storage.py` | SQLite storage for the watchlist and saved reports |
| `email_delivery.py` | Emails a report over SMTP (Gmail by default) |
| `paths.py` | Where the database and generated output live |

Outside the package: `tests/` (unit tests), `scripts/` (seed the watchlist; `smoke_*` scripts make live network calls), `docs/` ([roadmap](docs/roadmap.md), [decisions](docs/decisions.md), [news miner](docs/news-miner.md)).

## Tests

```powershell
uv run python -m unittest discover -s tests
```

GitHub Actions runs the suite and builds the package on every pull request and on every push to `main`.

## Roadmap

See [docs/roadmap.md](docs/roadmap.md) for the plan and [CHANGELOG.md](CHANGELOG.md) for released changes. Highlights:

- A weekly briefing, published as a web page and emailed every Sunday morning.
- A world-markets overview at the top, with large moves flagged.
- "What changed since last time": each report covers only news not seen before.
- Add stocks by company name instead of exact ticker symbols.

## License

[MIT](LICENSE)
