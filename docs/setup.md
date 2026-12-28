# Setup and usage

Everything needed to run The Weekly Close yourself: install, commands, the optional AI, email and holdings features, and where the files go. For what the project is, see the [README](../README.md).

## Install and run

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
uv run weekly-close look VOLV-B.ST                 # its last years, before you add it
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

## Optional: AI features

With a free Gemini key, each stock card gets a short AI-written summary, and the details an outlook with strengths and risks.

1. Sign in at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) and copy the key (or press **Create API key**). Don't link a billing account to its project: without one it stays on the free tier.
2. For the Sunday edition, save it as the repository secret `GEMINI_API_KEY` (**Settings > Secrets and variables > Actions > New repository secret**).
3. For reports on your own computer, set it in the environment and check it:

```powershell
$env:GOOGLE_API_KEY = "<your key>"
uv run weekly-close check-ai      # says whether the key works, or why not
```

What is sent to Google: the ticker and company name, the public numbers, ownership, news headlines and press release text. Theses and holdings are never sent.

Without a key, reports still generate: the web edition's cards leave the AI texts out and the full report shows a rule-based summary. Requests are spaced out to stay within the free limits, and when Gemini is busy a request is retried once before falling back. Set `LLM_PROVIDER=none` to turn the LLM off even when a key is set, and `LLM_MOCK=1` to use a fixed sample outlook during development.

## Report files

Each report is saved three ways in `output/`, with the same name: `.json` (the data), `.md` (Markdown) and `.html` (a page for desktop reading; open it in a browser). To rebuild the HTML page, for example after changing a template:

```powershell
uv run python -m weekly_close.report.html     # newest report in output/, or pass its .json or .md
uv run python -m weekly_close.report.html --beginner   # the same page with beginner mode on from the start
```

The web edition (one page per week, an archive, sparklines and interactive charts) is built into `output/site/` with `uv run python -m weekly_close.web`; see [docs/web-edition.md](web-edition.md) for the Sunday workflow and where it can be published.

## Optional: your holdings (private)

List what you own in `holdings.txt` (gitignored), one `TICKER SHARES AVERAGE_PRICE` per line, then:

```powershell
uv run python -m weekly_close.holdings     # writes output/holdings.html from the newest report
```

The page shows each position's value, gain since purchase, change this week and what it pays in dividends a year, with totals per currency. Holdings are never written into the report data or the web edition.

## Optional: email the report

Send the newest report in `output/` by email (Gmail SMTP; free). Create a Gmail [app password](https://myaccount.google.com/apppasswords) first, then:

```powershell
$env:WEEKLY_CLOSE_SMTP_USER = "you@gmail.com"
$env:WEEKLY_CLOSE_SMTP_PASSWORD = "<app password>"
$env:WEEKLY_CLOSE_EMAIL_TO = "you@gmail.com"        # comma-separate several
uv run python -m weekly_close.email_delivery          # or pass a report path
uv run python -m weekly_close.email_delivery --dry-run   # write an .eml file, send nothing
```

The email is a short teaser for the phone: the two-minute summary, the week's signals, the at-a-glance table and what is coming up. Set `WEEKLY_CLOSE_WEB_URL` to the web edition's address (or pass `--web-url`) and it links to that week's page; without it the Markdown report and its charts are attached. `WEEKLY_CLOSE_SMTP_HOST` and `WEEKLY_CLOSE_SMTP_PORT` select another SMTP-over-SSL server.

## Tests

```powershell
uv run python -m unittest discover -s tests
uvx ruff check .
```

GitHub Actions runs the suite, ruff and a package build on Ubuntu and Windows on every pull request and on every push to `main`.
