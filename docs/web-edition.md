# Web edition

A static site with one page per week and an archive. It is the desktop report page plus:

- **Archive:** every week at `/YYYY-WW/` (ISO year and week), an index page with the latest two-minute summary and a list of all weeks, and `/latest/` redirecting to the newest week. Each week page links to the archive and its neighbouring weeks.
- **Sparklines:** a six-month trend line in every row of the "At a glance" table (also in the desktop page). Plain inline SVG, no script.
- **Stock cards:** each stock leads with a short card, laid out like the stock-card mock-up in the backlog research: company name and ticker, last close with the week's and six months' change, a six-month trend line, a one-line **What changed** (this week's first signal, else the biggest change since the last stored week, else the price context), the **Scorecard** as five dots per row with an arrow when a score moved, and **Signals this week**. Metrics, news, ownership, the chart and the AI outlook are folded under "Show metrics, news and AI outlook" (`<details>`, so it works without script and prints open). The desktop page keeps the full sections.
- **Interactive price charts:** each stock's static chart is replaced by a chart with 1M / 3M / 6M periods and the close for any day on hover or tap. Plain JavaScript in the page, no libraries and no network requests. Without JavaScript the static PNG stays.

Pages carry `noindex, nofollow`, so search engines are asked not to list them. That is a request, not access control.

## Build it locally

```powershell
uv run weekly-close report --no-outlook       # or any earlier report in output/
uv run python -m weekly_close.web             # adds the newest report to output/site/ and rebuilds every page
uv run python -m weekly_close.web --no-add    # only rebuild, e.g. after a template change
```

Open `output/site/index.html` in a browser. Each week folder keeps its `report.json` and charts, and every page is re-rendered from that data on each build, so template changes reach old weeks too. A second run in the same week replaces that week.

## The Sunday workflow

`.github/workflows/weekly-publish.yml` runs the report, adds it to the site and keeps the site as the `web-edition` artifact (90 days). The next run starts from the last successful run's artifact, so the archive grows week by week without committing reports to the repository.

It is **off by default**: the schedule does nothing until the repository variable `WEEKLY_PUBLISH_ENABLED` is `true`, and nothing is deployed until `WEB_EDITION_TARGET` is set. A manual run (Actions > Weekly publish > Run workflow) builds and keeps the artifact; tick *Deploy* to deploy as well.

| Setting | Kind | Purpose |
|---------|------|---------|
| `WEEKLY_PUBLISH_ENABLED` | variable | `true` turns on the Sunday run (06:30 UTC: 07:30 Stockholm in winter, 08:30 in summer) |
| `WEEKLY_CLOSE_WATCHLIST` | variable | The watchlist, one ticker per line (`watchlist.txt` is gitignored). Variables are not public |
| `WEB_EDITION_TARGET` | variable | `cloudflare`, `github-pages`, or unset (build only) |
| `CLOUDFLARE_PAGES_PROJECT` | variable | Cloudflare Pages project name |
| `GEMINI_API_KEY` | secret | Optional; without it the outlook uses the rule-based fallback |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | secrets | For `cloudflare`: a token with the *Cloudflare Pages: Edit* permission |

**Failure alert:** when a run fails, a last job opens an issue labelled `publish-failure` (or comments on the open one). GitHub emails issue activity to the repository owner, so no extra service or secret is needed. Close the issue once fixed.

## Choosing where to publish

Every option below is free. What differs is who can read the site.

| Target | Who can read it | Notes |
|--------|-----------------|-------|
| unset (artifact only) | Anyone signed in to GitHub can download a public repository's artifacts | Nothing is served; download the artifact to read it |
| `github-pages` | Public | GitHub Free serves Pages from public repositories only, and the site is public. Enable Pages with *Source: GitHub Actions* |
| `cloudflare` | Public by URL unless protected | `*.pages.dev` sites are reachable by anyone with the address. To make it private, put the project behind Cloudflare Access (Zero Trust free plan) |

The site shows every watchlist stock and its numbers, so publishing it publishes the watchlist. Keep anything personal (holdings, prices paid) out of it until there is a private target (backlog B22).

## Known limits

- The state (seen news, last week's short interest, the weekly metric history) is carried between runs as a separate `weekly-state` artifact, restored from the last successful run like the site. If no run succeeds for 90 days it expires: news is marked **New** again and "What changed" starts over.
- GitHub pauses scheduled workflows in repositories without activity for 60 days; a run started by hand turns the schedule back on.
- If no run succeeds for 90 days the artifact chain expires and the archive starts again; the deployed site keeps the old weeks until the next deploy replaces it.
