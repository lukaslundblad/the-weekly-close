# CLAUDE.md

Guidance for coding agents working in this repository. Read this first, then [`docs/roadmap.md`](docs/roadmap.md) for what's in progress and [`docs/decisions.md`](docs/decisions.md) for why things are the way they are. If a `CLAUDE.local.md` exists next to this file, read it too: it holds the maintainer's local, private preferences.

## Project

The Weekly Close produces a **weekly market briefing for a personal watchlist** (Swedish focus, plus a world-markets overview). Goal: *free to run, clean to read, useful in 2 minutes or in 15.* Keep the README, docs, commit messages and PR text focused on the product and the engineering.

## Rules

1. **Free to run.** Nothing may cost money: no paid APIs, paid LLM calls, hosting or services. Use free tiers only (Gemini free tier, yfinance, public RSS, GitHub Actions/Pages, Gmail SMTP). Flag any proposal that could incur cost before building it.
2. **English only.** Code, identifiers, comments, docstrings, docs, reports, LLM prompts and output, commit messages and branch names. The one exception: keyword lists that match Swedish source text (e.g. `delårsrapport` in `src/weekly_close/news/cision.py`), kept in clearly named constants with an English comment.
3. **Commits use the configured git identity and credit the AI openly.** Every commit Claude writes ends with a `Co-Authored-By: Claude <noreply@anthropic.com>` trailer, so GitHub shows it as co-authored. No "Generated with" lines in commit messages.
4. **`main` is protected.** Changes reach `main` only through a pull request with green CI, and only after the maintainer has approved the merge (usually one integration branch at a time, see Workflow). Ask briefly: *"`<branch>`: <one-line summary>, CI green. OK to merge into main?"* Never force-push without explicit approval.
5. **No secrets in the repo.** API keys come from environment variables or GitHub Actions secrets.

## Workflow

- **Green vs. red changes:**
  - *Green* (inside the roadmap, low risk: bug fixes, tests, refactors, docs, planned features): branch, push, open a PR, get CI green, then ask to merge.
  - *Red* (changes scope, adds a data source or service, could cost money, changes what is public, deletes data, rewrites history): propose with a recommendation first and wait for an answer.
- **High tempo, fast CI/CD.** This project aims to deliver as much as possible, as fast as possible. CI is the safety net, not the maintainer's review of each small change. The maintainer does not test single small changes one at a time.
- **One branch = one scoped change** while building. Prefixes: `feat/`, `fix/`, `refactor/`, `docs/`, `ci/`, `chore/`, `test/`. Branch from `main`; avoid stacked PRs (see Gotchas). Parallel work can use git worktrees under `.claude/worktrees/` (gitignored).
- **Claude tests and looks first.** Before handing anything over, run it end to end and look at the result yourself: the tests and lint, then the real outputs (report, beginner mode, web edition, dashboard, email and push dry runs, holdings), rendered from `scripts/demo_edition.py` (offline demo data) or a live run, screenshotted with headless Chrome and checked for anything missing, broken or hard to find. Fix what you find. The maintainer only looks at the finished result: send screenshots and a short verdict, never a manual test checklist. Name only what you truly can't check (a real API key, real secrets, live publishing).
- **Batch for testing:** when several PRs are open, squash them all into one integration branch (`integration/<topic>`) with one PR to `main`, conflicts resolved and CI green. The maintainer tests that one branch, and it is merged to `main` in one go when it works; the individual PRs are then closed. Don't ask for approval PR by PR.
- **Commit messages:** [Conventional Commits](https://www.conventionalcommits.org/), `type(scope): summary`; the body explains why.
- **Keep docs current in the same PR:** `docs/roadmap.md` when work starts, finishes or is re-prioritised; `docs/decisions.md` when a product or technical decision is made; `CHANGELOG.md` (under *Unreleased*) for user-visible changes.

## Architecture

Package `weekly_close` in `src/` (src layout, installed editable by `uv sync`):

| Path (in `src/weekly_close/`) | Role |
|------|------|
| `cli.py` | Interactive menu and one-off commands (`report [--open]`, `open`, `check-ai`, `list`, `look`, `add`, `remove`); `run()` is the `weekly-close` entry point |
| `market_data.py` | Prices, metrics (incl. currency), performance via yfinance. Performance values are **fractions** (0.02 = 2%) |
| `yahoo.py` | One `yf.Ticker` and `.info` per symbol inside `run_cache()` (the report run); every yfinance call goes through it. Tests patch `weekly_close.yahoo.yf.Ticker` |
| `fi_registers.py` | Finansinspektionen's insider register (CSV export) and net short positions (the table on FI's register page, the aggregate file as fallback), fetched once per run for all issuers and matched to stocks by company name (`issuer_key`); insider purchases of the last 30 days with cluster buys, short interest with the weekly change (state in `short_interest.json` next to the seen-news file). Network functions return `None` instead of raising |
| `fundamentals.py` | EV/EBIT, gross profit to assets, ROIC, operating margin trend and the balance sheet measures (Piotroski F-score, net debt / EBITDA, interest cover, FCF yield, dividend cover) from yfinance's yearly statements, and 12-1 month momentum from a 13-month price history. Pure `*_from` functions plus `fetch_fundamentals` / `fetch_momentum`, which never raise |
| `first_look.py`, `report/first_look.py` | The last years of a stock that is new on the watchlist (no earlier week in `history.py` has it): numbers (`first_look_from` pure, `fetch_first_look` never raises) and wording. Also `weekly-close look TICKER` |
| `beta.py` | Beta against the stock's home index from weekly closes (`beta_from` pure, `fetch_beta` never raises), and which index belongs to which ticker suffix |
| `estimates.py` | Latest earnings surprise and analyst estimate revisions from yfinance (pure `*_from` functions plus `fetch_estimates`, which never raises and returns None without data) |
| `dividends.py`, `report/dividends.py` | Dividends per share by calendar year from the payments in Yahoo's price history (pure `dividends_from`, `fetch_dividends` never raises), comparing finished years only and keeping one-off payments apart; and the same in words. `None` is not known, no years is "pays none" |
| `peers.py`, `peers.toml`, `report/peers.py` | Similar companies: who they are (watchlist line, then the hand-picked list, then the same Yahoo industry in the Nordics), the same `.info` numbers for each, and the comparison in words and columns. One request per peer |
| `company_data.py` | yfinance company profile, news, ownership, insiders, analyst counts, earnings calendar |
| `news/buybacks.py` | Combines a company's weekly share buyback notices into one release with the total bought |
| `news/cision.py` | Cision RSS press releases: classification and full-text/PDF extraction ([docs](docs/news-miner.md)) |
| `news/company_pages.py` | Press releases from a company's own investor pages, for the few listed in `COMPANY_PAGES`; asked after Cision and before Yahoo |
| `news/yahoo_press.py` | Press releases from Yahoo's newswire list, asked only when neither has recent ones; keeps those that name the company up front |
| `news/nasdaq_stockholm.py` | Mostly placeholders (parked) |
| `llm/client.py` | `LLM_PROVIDER` setting and `LLMProvider` interface, prompt building, Gemini call (raw `urllib`, `v1beta`, spaced out for the free tier's 15 requests a minute, one retry when busy), `check_llm` behind `weekly-close check-ai`, AI outlook as structured JSON (`OUTLOOK_SCHEMA`; `generate_ai_outlook` returns a dict), rule-based fallback; the API key is read at call time |
| `report/builder.py` | Collects the run into a `WeeklyReport` (fetching, computing, charts; stocks in parallel) and saves `.json`, `.md` and `.html`; `generate_weekly_report` is the run. No wording or layout here |
| `report/model.py` | The report as data: `WeeklyReport`, `StockSnapshot` and friends (dataclasses, JSON round trip). Changes are fractions, dates ISO strings, missing values `None` |
| `report/clean.py` | `clean()` checks a report against the model's types before it is scored, saved and drawn: unusable values become missing. In `builder.py`, `_stage` (sections), `_part` (parts of a stock) and `_step` (work on collected data) keep one failure from spreading; wrap new sources in them. `tests/test_unexpected_data.py` feeds odd answers to every source: add new ones to its lists |
| `report/render.py`, `report/templates/` | Jinja2 templates turning a `WeeklyReport` into Markdown (`report.md.j2`, `stock.md.j2`) and HTML (`report.html.j2`, `stock.html.j2`); number formats come from `report/formatting.py` as filters. A new output is a new template |
| `report/sparkline.py` | Inline SVG sparklines for table rows (the `sparkline` template filter) |
| `web/site.py`, `web/__main__.py` | Web edition: copies a report's `.json` and charts into `output/site/YYYY-WW/`, renders every week (`web.html.j2`, its own layout, sharing `macros.html.j2` with the desktop report, with one `stock_card.html.j2` per stock, `web_chart.js`), the archive (`archive.html.j2`), the Atom feed (`web/feed.py`, `feed.xml`) and the dashboard over all weeks (`web/dashboard.py`, `dashboard.html.j2`); `python -m weekly_close.web` ([docs](docs/web-edition.md)) |
| `deadline.py` | `map_with_deadline` / `call_with_deadline`: work in daemon threads with a time limit per item; an item that runs over gets a fallback. The report's stages and stocks run through it (limits in `report/builder.py`) |
| `certificates.py` | `use_system_certificates()`: `truststore` makes `ssl` verify HTTPS with the OS trust store (fixes `CERTIFICATE_VERIFY_FAILED` on Windows); called in `cli.run` |
| `run_summary.py` | Records what worked and failed during a run and logs one summary line at the end; recording outside a run is a no-op |
| `rates.py` | Swedish rates panel (policy rate, 3-month treasury bill, 2- and 10-year government bonds) from the Riksbank SWEA API; four calls per run, never raises |
| `sectors.py` | Sector lenses (investment companies, property companies, banks): LLM extraction from the latest financial report with a schema, keeping only figures whose quote is in the text; runs with the AI outlook |
| `world.py` | World-markets table (indices, FX, commodities, rates) with volatility-relative move flags |
| `report/summary.py` | "The week in two minutes": pure functions turning index and stock moves into summary bullets |
| `report/scorecard.py` | Scorecard (Value, Quality, Momentum, Sentiment, Risk: 1 to 5 by rank within the watchlist; what they have been worth: `scripts/backtest_scorecard.py`, [docs](docs/scorecard-test.md)) and "Signals this week" (pure functions; filled in `collect_report`) |
| `report/tips.py`, `web/tips.py` | Buy and sell tips by one fixed rule (`RULE`; change it only together with `RULE_VERSION` and a new run of `scripts/backtest_tips.py`, [docs](docs/tips-test.md)), the score of the previous edition's tips (kept in `history.py`, priced in `collect_tips_result`), and the site's tips page with the running score |
| `report/splits.py` | Share splits of the last 60 days from the price history, as data and as a sentence (signals, holdings page, dashboard) |
| `report/year.py` | Change so far this year, and the look back at a finished year (`WeeklyReport.year`) that only a report made 1 to 7 January has (pure functions) |
| `report/spread.py` | How spread out the positions on the private holdings page are: largest share, swings together and one by one, most similar pair (pure functions) |
| `report/context.py` | Price context lines: position in the 52-week range, unusual weekly volume (pure functions) |
| `report/explain.py` | Beginner mode's "what this means" lines: one pure function per metric with fixed bands, risk first, watchlist middle once 3 stocks have the number. No advice, no LLM |
| `report/glossary.py`, `report/glossary.toml` | The glossary as data (term, meaning, keep in mind, plain definition); generates `docs/metrics-glossary.md` |
| `report/html.py` | Page style (`STYLE`) and the command that rebuilds a report's HTML page from its `.json` |
| `history.py` | Each week's numbers per stock (`history/YYYY-WW.json` next to the seen-news file) and the "What changed since week N" lines from the newest earlier week; `apply_history` runs in `save_report_files` and never raises |
| `seen_news.py` | Which news items and press releases earlier reports showed (JSON state file, `WEEKLY_CLOSE_STATE_PATH`), so reports mark what is new |
| `email_delivery.py` | Emails a report over SMTP with SSL: the HTML teaser (`email.html.j2` / `email.txt.j2`) from the report's `.json`, linking to `WEEKLY_CLOSE_WEB_URL/YYYY-WW/`; settings from `WEEKLY_CLOSE_SMTP_*` / `WEEKLY_CLOSE_EMAIL_TO`; `--dry-run` writes `.eml` |
| `insider_alert.py` | Daily email of new insider purchases in watchlist stocks ([docs](docs/insider-signals.md)); `insider_alerts.json` next to the seen-news file holds hashes of what was seen; `--dry-run`. Run by `.github/workflows/insider-alert.yml`, off unless `INSIDER_ALERT_ENABLED` is `true` |
| `results.py` | The latest quarter's figures, estimates and price reaction (`figures_from`, `reaction_from`: pure), shared by the results-day email and the report; `latest_results` finds the past week's report from the day and estimates last week's history kept |
| `results_day.py`, `report/results.py` | Email on the day a stock reports ([docs](docs/results-day.md)): saves the estimates beforehand in `results_day.json` next to the seen-news file, then one email per report; `report/results.py` has the data and wording (pure). `--dry-run`, `--preview TICKER DAY`. Run by `.github/workflows/results-day.yml`, off unless `RESULTS_DAY_ENABLED` is `true` |
| `nordic_insiders.py`, `insider_notices.py` | Insider purchases for `.OL`, `.CO` and `.HE` tickers: the first lists the exchanges' announcements (NewsWeb, Nasdaq) once per run and picks the company's, the second turns an announcement's text into `Purchase` objects (pure functions). `insider_forms.py` reads the EU form out of the PDFs Danish companies attach, by where the text stands on the page. Used by `insider_alert.py` only, never the report: Oslo Børs allows private use only and the report is public. Tests patch `nordic_insiders._get` |
| `us_cfo.py` | The list of American CFO purchases outside the watchlist: reads every Form 4 of the last seven days from the SEC in a background thread started by `collect_report` (minutes; at most 7 requests a second), keeps the days in `us_filings.json` next to the seen-news file, then picks CFOs and asks Yahoo for prices. Off without `SEC_CONTACT`. Tests patch `weekly_close.us_cfo.start` |
| `report/insiders.py` | One company's insider purchases as data and as a sentence, shared by the report and the alert. Facts only: no score passed the backtest (`scripts/backtest_insiders.py`) |
| `push.py` | Optional ntfy phone push of the week's flagged moves (`WEEKLY_CLOSE_NTFY_TOPIC`); one message per report, none in a quiet week; `--dry-run` |
| `watchlist.py` | Watchlist file (`watchlist.txt`): read, write, one-time move from the database; company-name search via `yf.Search`. A line may end with `| thesis: ...; watch: ...; peers: ...` |
| `thesis.py` | Thesis tracker: parses the watch rule (`operating_margin > 6% and pe < 15`) and checks it against a stock each week (pure functions) |
| `storage.py` | SQLite (`bot_data.db`, local only, gitignored): saved reports; its watchlist table is only read once, to move it to `watchlist.txt` |
| `holdings.py` | Private holdings page: `holdings.txt` (gitignored, `WEEKLY_CLOSE_HOLDINGS_PATH`) valued at a report's prices into `holdings.html`; never part of the report data or web edition |
| `paths.py` | `DB_PATH`, `WATCHLIST_PATH`, `OUTPUT_DIR` (`output/`, gitignored), chart and log locations |

Outside the package: `tests/` (`unittest`, file names mirror modules; must pass with no API key and without live network assertions), `scripts/` (`import_watchlist.py`; `smoke_*.py` are manual live-network checks, **not** tests), `docs/`.

## Commands

```powershell
uv sync                                         # install
uv run weekly-close                             # run the CLI (or: uv run python -m weekly_close)
uv run weekly-close report --no-outlook          # one-off report, prints its path (see --help)
uv run python -m unittest discover -s tests     # tests (CI runs the same)
uvx ruff check .                                # lint (CI runs the same; config in pyproject.toml: E4/E7/E9/F, B, UP, SIM)
uv run --with mypy mypy                         # type check of src/ (CI runs it non-blocking for now)
uv run weekly-close open                        # add the newest report to the web edition and open it in the browser
uv run python scripts/demo_edition.py output/demo; uv run python -m weekly_close.web --site output/demo/site output/demo/weekly_close_*.json   # two offline demo weeks to look at
uv run --with coverage coverage run --source=src -m unittest discover -s tests; uv run --with coverage coverage report   # coverage (CI shows it on each run's summary page)
```

Env vars:

- `GOOGLE_API_KEY` / `GEMINI_API_KEY`: Gemini key.
- `LLM_PROVIDER=gemini|none` (default `gemini`; `none` always uses the rule-based fallback).
- `LLM_MOCK=1`: fixed sample outlook for development.
- `WEEKLY_CLOSE_NO_LLM_CACHE=1`: skip the 24-hour outlook cache in `output/llm_cache.json`, e.g. while changing the prompt.
- `WEEKLY_CLOSE_AUDIENCE=standard|beginner` (default `standard`; `report --beginner` does the same): beginner mode in the Markdown, and its button on from the start in the HTML and web edition.
- `WEEKLY_CLOSE_STATE_PATH`: where the seen-news memory is kept (default `output/seen_news.json`). Last week's short interest (`short_interest.json`) and the weekly history (`history/`) are kept in the same folder.
- `SEC_CONTACT`: email address the SEC asks automated readers for; turns on the list of American CFO purchases. The Sunday run uses `WEEKLY_CLOSE_SMTP_USER` for it. Sent to sec.gov only; never log it.
- `WEEKLY_CLOSE_SMTP_USER` / `WEEKLY_CLOSE_SMTP_PASSWORD` (Gmail app password) / `WEEKLY_CLOSE_EMAIL_TO`: email delivery. `WEEKLY_CLOSE_WEB_URL`: the web edition's root, which the email links to. Never send real email from tests: `send_email` takes an `smtp_factory` to mock.
- `WEEKLY_CLOSE_SITE_NOTICE`: a banner line on every web edition page (the public demo says its prices are sample data); unset, no banner.
- `WEEKLY_CLOSE_HIDE_TIPS=1`: the web edition leaves out the tips, in the pages and in the kept `report.json`. The public demo sets it.
- `WEEKLY_CLOSE_NTFY_TOPIC` (and optional `WEEKLY_CLOSE_NTFY_SERVER`, `WEEKLY_CLOSE_EDITION_URL`): phone push. Never post from tests: `send` takes a `post` function to mock.

Logging: warnings and a one-line run summary go to stderr through the `logging` module (configured in `cli.run`); stdout is kept for results such as the report path. Use `log = logging.getLogger(__name__)`, not `print`, for warnings in library code.

Weekly publish: `.github/workflows/weekly-publish.yml` builds the web edition on Sundays; off unless the `WEEKLY_PUBLISH_ENABLED` variable is `true`, and deploys only when `WEB_EDITION_TARGET` is set (see [docs/web-edition.md](docs/web-edition.md)). Changing the target changes what is public: a red change.

Demo site: `.github/workflows/demo-pages.yml` publishes the offline demo edition (`scripts/demo_edition.py`) to GitHub Pages on pushes to `main` that touch `src/` or the demo data; it stands down while `WEB_EDITION_TARGET` is `github-pages`.

CI: one workflow, `.github/workflows/ci.yml` (`uv sync --locked`, entry point check, tests, package build) on Ubuntu and Windows, on every PR and push to `main`. `uv sync --locked` fails when `uv.lock` is out of date: run `uv lock` and commit it with the `pyproject.toml` change; can be started by hand (`gh workflow run ci.yml --ref <branch>`). GitHub sometimes starts PR runs several minutes late.

## Gotchas

- The Gemini key and `LLM_PROVIDER` are read at call time: tests set them with `patch.dict(os.environ, {"GOOGLE_API_KEY": ..., "GEMINI_API_KEY": ""})` (an empty value counts as unset). Patch `weekly_close.llm.client.LLM_ERROR_LOG` to keep logs out of `output/`, and `weekly_close.llm.client.time.sleep` to skip the busy-retry pause and the spacing between requests. Run tests with the key unset too: CI has no key.
- The Markdown report is checked byte for byte against `tests/data/golden_report.md`, built from fixed offline data (`tests/report_fixture.py`). After an intended change to the report text, regenerate it with `uv run python tests/report_fixture.py` and review the diff.
- `docs/metrics-glossary.md` is generated: edit `report/glossary.toml`, then run `uv run python -m weekly_close.report.glossary`; a test fails while they differ. A new metric needs a glossary entry and a `tip("key")` in `stock.html.j2`; a test fails when a `tip` key has no plain definition.
- Templates use `trim_blocks`/`lstrip_blocks`: a line ending in a `{% ... %}` tag loses its newline, so blank lines in `.md.j2` templates are deliberate.
- Stock sections are built in parallel threads: anything they share (caches, files, charts) needs a lock, and the SQLite connection must only be used on the calling thread.
- Windows / PowerShell 5.1: `Set-Content -Encoding utf8` writes a BOM, which breaks `pyproject.toml` parsing. Write files with editor tools or .NET `UTF8Encoding($false)`. Passing strings with embedded double quotes to native commands (e.g. `git commit -m`) can break; use `-F <file>`.
- yfinance: tests with fake tickers print 404 noise (expected). Yahoo's news endpoint is unreliable; `fetch_ticker_news` returns an empty list when it is down.
- Python ≥ 3.14, managed with `uv`. Use `unittest` (pytest is not installed).
- Stacked PRs: `gh pr merge --delete-branch` deletes the next PR's base, and GitHub then **closes** that PR instead of retargeting it. If stacking is unavoidable, retarget the child (`gh pr edit <n> --base main`) before merging the parent.
