# CLAUDE.md

Context for AI coding agents working in this repo. Read this first, then `docs/STATUS.md` for where things stand right now.

## What this project is

StrattonOakbot produces a **weekly market briefing for a personal watchlist** (Swedish focus, plus a world/macro overview). Goal: *free to run, clean to read, useful in 2 minutes or in 15.*

- Keep the README, docs, commit messages and PR text focused on the product and the engineering, written as a personal project.

## Hard rules (never break these)

1. **Zero cost.** Nothing may cost the owner money: no paid APIs, paid LLM calls, hosting or services. Use free tiers only (Gemini free tier, yfinance, public RSS, GitHub Actions/Pages, Gmail SMTP). If a proposal could ever incur cost, flag it before building.
2. **English only.** All code, identifiers, comments, docstrings, docs, reports, LLM prompts/output, commit messages and branch names are in English. Nothing in Swedish. Only exception: keyword lists used to *match Swedish source text* (e.g. `delårsrapport` in `src/strattonoakbot/news/cision.py`), kept in clearly named constants with an English comment.
3. **Commits are authored as the owner only.** Use the configured git identity. Never add `Co-Authored-By` or "Generated with" trailers.
4. **`main` is protected.** Never push or merge to `main` without asking the owner first. A brief question is enough: *"`<branch>`: <one-line summary>, CI green. OK to merge into main?"* Never force-push without explicit approval.
5. **No secrets in the repo.** API keys come from environment variables / GitHub Actions secrets.

## Working agreement

- **Design decisions stay with the maintainer.** Bring decisions with a recommendation and short trade-offs; the owner has the final word. Within the agreed scope, take routine decisions yourself.
- **Green vs. red changes:**
  - *Green* (inside agreed scope, low risk: bug fixes, tests, refactors, docs, planned features): just do it on a branch, push, open a PR, get CI green, then ask to merge.
  - *Red* (changes scope or vision, adds a data source/service, anything that could cost money, changes what is public, deletes data, rewrites history): propose first and wait for an answer.
- **One branch = one scoped change.** Don't bundle unrelated work. Prefixes: `feat/`, `fix/`, `refactor/`, `docs/`, `ci/`, `chore/`, `test/`. Use a git worktree per branch so several changes can run in parallel (worktrees live under `.claude/worktrees/`, which is gitignored).
- **Integrate early:** small PRs into `main`, merged as soon as CI is green and the owner says OK; delete the branch afterwards.
- **Commit messages:** Conventional Commits, `type(scope): summary` (e.g. `feat(report): add world status section`), body explains why.
- **Keep `docs/STATUS.md` current.** It is the owner's quick overview. Update it in the same PR when a change completes, starts or re-prioritises something, and log owner decisions there.

## Product decisions (agreed 2026-12-02)

- **Cadence:** weekly, ready **Sunday ~07:30 Europe/Stockholm** (GitHub Actions cron in UTC; schedule early since cron can be delayed). Manual runs via the CLI still work.
- **Delivery:** HTML page on GitHub Pages **and** an email (Gmail SMTP with an app password stored as a secret).
- **Report layout, top to bottom:** TL;DR (3–5 takeaways and things to watch) → World status (major indexes, USD/SEK, oil, gold, VIX; large overnight moves flagged at the top) → Watchlist at a glance (table) → one card per stock (what changed since the last report, financial reports, ownership, charts). Clean, good-looking, clear sections.
- **Takeaways, not advice:** frame as observations and things to watch, never buy/sell/hold calls. Keep the "not investment advice" note.
- **Watchlist:** a file in the repo (planned), with add-by-company-name search (Yahoo search via `yf.Search`) so exact tickers aren't needed. Public for now (revisit later, see STATUS).
- **LLM:** provider chosen by setting (`LLM_PROVIDER`), default Gemini free tier, with the deterministic rule-based fallback as the last resort. A Claude API adapter is out of scope while it would cost money. A local model (e.g. Ollama) is the free backup option.
- **Parked:** SEC/EDGAR and US filings, Avanza support, finishing the Nasdaq Stockholm fetcher, Q&A beyond the CLI.

## Architecture

| Path | Role |
|------|------|
Package `strattonoakbot` in `src/` (src layout; installed editable by `uv sync`):

| Path (in `src/strattonoakbot/`) | Role |
|------|------|
| `cli.py` | Interactive menu; `run()` is the `strattonoakbot` entry point |
| `market_data.py` | Prices, metrics (incl. currency), performance via yfinance. Performance values are **fractions** (0.02 = 2%) |
| `company_data.py` | yfinance company profile, news, ownership, insiders, analyst counts, earnings calendar |
| `news/cision.py` | Cision RSS press releases: classification + full-text/PDF extraction |
| `news/nasdaq_stockholm.py` | Mostly placeholders (parked) |
| `llm/client.py` | Prompt building, Gemini call (raw `urllib`), structured JSON forecast, fallbacks |
| `report/builder.py` | Builds the Markdown report and matplotlib charts |
| `storage.py` | SQLite (`bot_data.db`, local only, gitignored): watchlist + saved reports |
| `paths.py` | `DB_PATH`, `OUTPUT_DIR` (`output/`, gitignored), graph and log locations |

Outside the package: `tests/` (unit tests, mirror module names), `scripts/` (`import_watchlist.py`; `smoke_*.py` are manual live-network checks, **not** unit tests).
| `tests/` | `unittest` suite. Must pass with no API key and no network-dependent assertions |

## Commands

```powershell
uv sync                                         # install (add --extra pdf for PDF extraction)
uv run strattonoakbot                           # run the CLI (or: uv run python -m strattonoakbot)
uv run python -m unittest discover -s tests     # tests (CI runs the same)
```

Env vars: `GOOGLE_API_KEY` / `GEMINI_API_KEY` (Gemini), `LLM_MOCK=1` (fixed sample forecast for development).

## Gotchas

- `GOOGLE_API_KEY` is read **at import time** in `llm/client.py`; tests must patch `strattonoakbot.llm.client.GOOGLE_API_KEY`, not `os.environ`. Likewise patch `strattonoakbot.llm.client.LLM_ERROR_LOG` to keep test logs out of `output/`. Run tests with the key unset too: the owner's machine has one, CI doesn't.
- Windows / PowerShell 5.1: `Set-Content -Encoding utf8` writes a BOM, which breaks `pyproject.toml` parsing. Write files with the editor tools or .NET `UTF8Encoding($false)`.
- yfinance calls in tests can print 404 noise for fake tickers; that is expected.
- Python ≥ 3.14, managed with `uv`; the `.venv` has no pytest. Use `unittest`.
- `gh` may not be on PATH in a running session right after install; it lives at `C:\Program Files\GitHub CLI\gh.exe`.
- Stacked PRs: merging with `gh pr merge --delete-branch` deletes the base of the next PR, and GitHub then **closes** that PR instead of retargeting it. Prefer unstacked PRs off `main`; if stacked, retarget the child (`gh pr edit <n> --base main`) before deleting the parent branch.
- CI is one workflow, `.github/workflows/ci.yml` (tests + package build on every PR and push to `main`, manual runs via the Actions tab).
