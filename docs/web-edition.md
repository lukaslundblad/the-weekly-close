# Web edition

A static site with one page per week and an archive. It is the desktop report page plus:

- **Archive:** every week at `/YYYY-WW/` (ISO year and week), an index page with the latest two-minute summary and a list of all weeks, and `/latest/` redirecting to the newest week. Each week page links to the archive and its neighbouring weeks.
- **Sparklines:** a six-month trend line in every row of the "At a glance" table (also in the desktop page). Plain inline SVG, no script.
- **Stock cards:** each stock leads with a short card, laid out like the stock-card mock-up in the backlog research: company name and ticker, last close with the week's and six months' change, a six-month trend line, a one-line **What changed** (this week's first signal, else the biggest change since the last stored week, else the price context), the **Scorecard** as five dots per row with an arrow when a score moved, and **Signals this week**. With a Gemini key, an **AI summary** of one or two sentences follows, marked as AI-written. Metrics, news, ownership, the chart and the rest of the AI outlook are folded under "Show metrics, news and AI outlook" (`<details>`, so it works without script and prints open). The desktop page keeps the full sections.
- **Interactive price charts:** each stock's static chart is replaced by a chart with 1M / 3M / 6M periods and the close for any day on hover or tap. Plain JavaScript in the page, no libraries and no network requests. Without JavaScript the static PNG stays.

- **Atom feed:** `feed.xml` lists the latest 20 weeks with their two-minute summaries, so any feed reader picks up a new edition. Set the variable `WEEKLY_CLOSE_EDITION_URL` to the site's public address to give the feed absolute links (recommended; without it links are relative to the feed).

- **Tips:** `/tips/` shows this week's buy and sell tips, how the last ones did, the running score over every stored week, and [what the backtest found](tips-test.md). Built from the weeks' `report.json`.

- **Dashboard:** `/dashboard/` shows every stock's numbers over all stored weeks: pick a measure (last close, P/E, EV/EBIT, ROIC, operating margin, momentum, volatility, dividend yield, short interest) and get one small chart per stock with its first and latest value. Built from the weeks' `report.json`, so it needs no extra state. Plain SVG and JavaScript, like the price charts.

**Public demo:** the `Demo site` workflow (`.github/workflows/demo-pages.yml`) builds two weeks from the offline demo data and publishes them to GitHub Pages on pushes to `main`, with a banner on every page set by `WEEKLY_CLOSE_SITE_NOTICE` (any text; unset means no banner). `WEEKLY_CLOSE_HIDE_TIPS=1` keeps the tips out of it. Pages hosts one site per repository, so the workflow does nothing while `WEB_EDITION_TARGET` is `github-pages`.

Pages carry `noindex, nofollow`, so search engines are asked not to list them. That is a request, not access control.

## Build it locally

```powershell
uv run weekly-close report --no-outlook       # or any earlier report in output/
uv run python -m weekly_close.web             # adds the newest report to output/site/ and rebuilds every page
uv run python -m weekly_close.web --no-add    # only rebuild, e.g. after a template change
uv run python -m weekly_close.web --beginner  # week pages with beginner mode on from the start
```

`uv run weekly-close open` (or `weekly-close report --open`, or menu option 4 or 5) adds the newest report to the site and opens that week in your browser, so there is nothing to look for in folders. The pages link to each other's `index.html` files, so they also work opened straight from disk. Each week folder keeps its `report.json` and charts, and every page is re-rendered from that data on each build, so template changes reach old weeks too. A second run in the same week replaces that week.

## The Sunday workflow

`.github/workflows/weekly-publish.yml` runs the report, adds it to the site and keeps the site as the `web-edition` artifact (90 days). The next run starts from the last successful run's artifact, so the archive grows week by week without committing reports to the repository.

It is **off by default**: the schedule does nothing until the repository variable `WEEKLY_PUBLISH_ENABLED` is `true`, and nothing is deployed until `WEB_EDITION_TARGET` is set. The schedule has one start an hour from Saturday afternoon to Sunday morning, because GitHub often begins scheduled runs hours late. The first start that begins on Sunday, Stockholm time, publishes and leaves a `published-YYYY-MM-DD` artifact; the others see it and stop within seconds. If an attempt fails before the site is deployed, the next start tries again. The email therefore usually arrives during the night.

A manual run (Actions > Weekly publish > Run workflow) builds and keeps the artifact; tick *Deploy* to deploy as well.

| Setting | Kind | Purpose |
|---------|------|---------|
| `WEEKLY_PUBLISH_ENABLED` | variable | `true` turns on the Sunday run, ready before 09:00 Stockholm time |
| `WEEKLY_CLOSE_WATCHLIST` | variable | The watchlist, one ticker per line (`watchlist.txt` is gitignored). Variables are not public |
| `WEEKLY_CLOSE_AUDIENCE` | variable | Optional; `beginner` starts the week pages with beginner mode on (plain-language notes and definitions). Every week page has a **Beginner mode** button either way, and the reader's last click is remembered in their browser |
| `WEB_EDITION_TARGET` | variable | `cloudflare`, `github-pages`, or unset (build only) |
| `CLOUDFLARE_PAGES_PROJECT` | variable | Cloudflare Pages project name |
| `WEEKLY_CLOSE_EMAIL_ENABLED` | variable | `true` sends the teaser email after each deploy (no email without a deploy, so the link always works) |
| `WEEKLY_CLOSE_WEB_URL` | variable | The deployed site's root address, e.g. `https://<project>.pages.dev`; the email links to `<root>/YYYY-WW/` |
| `WEEKLY_CLOSE_SMTP_USER`, `WEEKLY_CLOSE_SMTP_PASSWORD`, `WEEKLY_CLOSE_EMAIL_TO` | secrets | For the email: the Gmail account, its app password, and the recipients. The Gmail address is also the contact the SEC asks for, which turns on the list of [American finance chiefs buying](insider-signals.md#american-finance-chiefs-outside-the-watchlist) |
| `GEMINI_API_KEY` | secret | Optional: AI texts on the stock cards ([how to get a free key](setup.md#optional-ai-features)). Each run's summary page says whether the key works; without one the cards have no AI texts |
| `ARCHIVE_KEY` | secret | Required. A long random text that encrypts the kept site and state (`scripts/private_artifact.sh`). Without it the run stops, since anyone signed in to GitHub could download them from a public repository, tips included. Don't change it: the next run could not read the archive |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | secrets | For `cloudflare`: a token with the *Cloudflare Pages: Edit* permission |

**Failure alert:** when a run fails, a last job opens an issue labelled `publish-failure` (or comments on the open one). GitHub emails issue activity to the repository owner, so no extra service or secret is needed. Close the issue once fixed.

## Choosing where to publish

Every option below is free. What differs is who can read the site.

| Target | Who can read it | Notes |
|--------|-----------------|-------|
| unset (artifact only) | Anyone signed in to GitHub can download a public repository's artifacts | Nothing is served; download the artifact to read it |
| `github-pages` | Public | GitHub Free serves Pages from public repositories only, and the site is public. Enable Pages with *Source: GitHub Actions* |
| `cloudflare` | Public by URL unless protected | `*.pages.dev` sites are reachable by anyone with the address. To make it private, put the project behind Cloudflare Access (Zero Trust free plan) |

**Keep it private.** The site gives buy and sell tips, and the EU rules on investment recommendations also cover private people who publish them, so it is meant to be behind a login. Two things are needed: `ARCHIVE_KEY` above, and Cloudflare Access on the `*.pages.dev` address. Turning on the access policy in the Pages project only protects the preview addresses; follow [Cloudflare's steps](https://developers.cloudflare.com/pages/platform/known-issues/) to cover the main one too, then open the site in a private window to check that it asks for a login. A feed reader can't read `feed.xml` behind the login.

The site shows every watchlist stock and its numbers, so publishing it publishes the watchlist. Holdings are kept out of it by design: `python -m weekly_close.holdings` writes a separate local page and never touches the report data or the site.

## Phone push (optional)

`python -m weekly_close.push` sends one ntfy notification per report when something stands out: a stock moving at least twice its usual weekly move, an insider cluster buy, or a flagged world-market move. Quiet weeks send nothing. `--dry-run` prints the notification instead.

To turn it on for the Sunday run: install the ntfy app, subscribe to a long random topic name, and store that name as the repository secret `WEEKLY_CLOSE_NTFY_TOPIC`. Optionally set the variable `WEEKLY_CLOSE_EDITION_URL` (the site's root, for example `https://<project>.pages.dev`, the same value the Atom feed uses) so tapping the notification opens the site. The push runs only on deploying runs. ntfy.sh is free with no account; anyone who knows the topic can read it, so treat the name as a password, and the message names only tickers and moves.

## Known limits

- The state (seen news, last week's short interest, the weekly metric history) is carried between runs as a separate `weekly-state` artifact, restored from the last successful run like the site. If no run succeeds for 90 days it expires: news is marked **New** again and "What changed" starts over.
- GitHub switches off scheduled workflows in public repositories after 60 days without activity. The `Keep schedules alive` workflow prevents that by enabling every workflow again once a week; one you switch off by hand stays off. GitHub doesn't document that enabling restarts the count, though other projects rely on it. If a schedule is paused anyway, GitHub emails a warning first, and **Enable workflow** on the Actions tab turns it back on.
- If no run succeeds for 90 days the artifact chain expires and the archive starts again; the deployed site keeps the old weeks until the next deploy replaces it.
