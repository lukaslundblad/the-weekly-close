# Roadmap

*Last updated: 2026-12-05*

**Goal:** a weekly market briefing for a personal watchlist. Free to run, clean to read, useful in 2 minutes or in 15.

Each item is one branch and one pull request. Released changes are listed in the [changelog](../CHANGELOG.md); the reasoning behind choices is in [decisions](decisions.md).

## Now

- **v0.1.0** released on 2026-12-02 (on-demand Markdown report).
- Merged for **v0.2.0** (see the changelog under *Unreleased*): press releases in the report, `LLM_PROVIDER` setting, watchlist file with search by name, world markets, HTML report, memory of earlier news, email delivery, plus the weekly summary, at-a-glance table, price context, risk measures, "Coming up" and several fixes.
- Code cleanup from the backlog research (B1 to B4): faster, parallel data fetching; structured Gemini output; "AI outlook" naming and run-summary logging; the report saved as data and rendered with templates.
- Merged from the backlog research: new metrics (B5: EV/EBIT, gross profit to assets, ROIC, operating margin trend, 12-1 month momentum), insider purchases (B6) and short interest (B7) from Finansinspektionen's registers.
- Merged: the web edition for item 7 (site with weekly archive, sparklines, interactive charts, Sunday workflow with failure alert). It stays off until a publish target is chosen.

- Overnight backlog PRs (B11 onwards) open for review: weekly metric history with "What changed" (B11); scorecard and "Signals this week" (B12); web edition stock cards from the mock-up.

## Next

| # | Branch | What it delivers |
|---|--------|------------------|
| 7 | `feat/web-edition` | Scheduled run every Sunday ~07:30 (Stockholm): web edition with a weekly archive; publish target (Cloudflare Pages or GitHub Pages) still to choose |
| 8b | `feat/email-html` | HTML body for the email, a template over the report data (today: plain text with the Markdown file and charts attached) |
| 6b | `feat/seen-press-releases` | Use the news memory for press releases too, so they are also marked **New** |

Target for **v0.2.0**: item 7, i.e. the weekly briefing delivered by web page and email.

## Later / parked

- US filings (SEC/EDGAR), Avanza support, finishing the Nasdaq Stockholm fetcher, Q&A beyond the CLI.
- Corporate actions (dividends, buybacks, splits), deeper first-time analysis of newly added stocks, sector peer comparison.
- Phone-friendly report layout.

## Open questions

- **Public watchlist:** the scheduled run needs the watchlist in the repository, which makes it public. Acceptable for now; could move to a private GitHub variable.
- **Scheduled workflow inactivity:** GitHub can pause scheduled workflows in repositories without recent activity; decide how the weekly job keeps itself alive.
