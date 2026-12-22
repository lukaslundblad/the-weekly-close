# Roadmap

*Last updated: 2026-12-22*

**Goal:** a weekly market briefing for a personal watchlist. Free to run, clean to read, useful in 2 minutes or in 15.

Each item is one branch and one pull request. Released changes are listed in the [changelog](../CHANGELOG.md); the reasoning behind choices is in [decisions](decisions.md).

## Now

- **v0.2.0** released on 2026-12-18: the weekly briefing as a web edition, teaser email and phone push (all ready to switch on), scorecard and signals, beginner mode, theses, sector lenses, Swedish rates and FI registers, a public demo site, plus time limits on every report stage. See the [changelog](../CHANGELOG.md).
- **v0.1.0** released on 2026-12-02 (on-demand Markdown report).
- In **v0.2.0**: press releases in the report, `LLM_PROVIDER` setting, watchlist file with search by name, world markets, HTML report, memory of earlier news, email delivery, plus the weekly summary, at-a-glance table, price context, risk measures, "Coming up" and several fixes.
- Code cleanup from the backlog research (B1 to B4): faster, parallel data fetching; structured Gemini output; "AI outlook" naming and run-summary logging; the report saved as data and rendered with templates.
- Merged from the backlog research: new metrics (B5: EV/EBIT, gross profit to assets, ROIC, operating margin trend, 12-1 month momentum), insider purchases (B6) and short interest (B7) from Finansinspektionen's registers.
- Merged: the web edition for item 7 (site with weekly archive, sparklines, interactive charts, Sunday workflow with failure alert). It stays off until a publish target is chosen.

- Merged on 2026-12-17 as one batch (PR #61): the teaser email (B9), beginner mode (B10), weekly metric history with "What changed" (B11), scorecard and "Signals this week" (B12), web stock cards, thesis tracker (B16), balance sheet and cash measures (B19), earnings surprise and estimate revisions (B13), phone push through ntfy (B14), Riksbank rates panel (B21), Atom feed (B24, feed part), private holdings page (B22, local part), history dashboard (B23), sector lenses (B20), press release coverage check (B18) and stricter lint.

## Next

**v0.3.0**, planned for Sunday 2026-12-27, once that morning's automatic run has worked. Goal: the briefing arrives by web page and email every Sunday without a manual run, and says more about insiders and company news. The work is collected on `release/v0.3.0` and reaches `main` in one pull request.

| Item | Status |
|------|--------|
| New look for the web edition | In `main` |
| Protection against unexpected data, and clearer email errors | In `main` |
| The Sunday run and email switched on (item 7) | On, ready before 09:00; first automatic edition due 2026-12-27 |
| Scheduled runs kept from being paused by GitHub | On the release branch |
| Better insider signals, with a daily alert | In progress |
| Press releases marked **New** (item 6b), Yahoo news shown again, and press releases for companies not on Cision | On the release branch |

## Later / parked

- MFN as a third press-release source (B18), for the companies neither Cision nor Yahoo covers (Swedencare, Protector Forsikring): needs a free personal feed from MFN. Nasdaq Nordic's feeds were checked and carry no company releases.

- US filings (SEC/EDGAR), Avanza support, finishing the Nasdaq Stockholm fetcher, Q&A beyond the CLI.
- Corporate actions (dividends, buybacks, splits), deeper first-time analysis of newly added stocks, sector peer comparison.
- Phone-friendly report layout.

## Open questions

- **Public watchlist:** the scheduled run reads the watchlist from the private `WEEKLY_CLOSE_WATCHLIST` variable, but a public web edition still shows every stock on it; see the publish target choice.
