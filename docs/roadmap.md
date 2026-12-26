# Roadmap

*Last updated: 2026-12-22*

**Goal:** a weekly market briefing for a personal watchlist. Free to run, clean to read, useful in 2 minutes or in 15.

Each item is one branch and one pull request. Released changes are listed in the [changelog](../CHANGELOG.md); the reasoning behind choices is in [decisions](decisions.md).

## Now

- **v0.3.0** released on 2026-12-27: the briefing arrives by web page and email every Sunday before 09:00 without a manual run, in a new layout; insider purchases say more and can be emailed the same evening; news is back and press releases cover more companies; one bad source no longer takes down more than its own part. See the [changelog](../CHANGELOG.md).
- **v0.2.0** released on 2026-12-18: the weekly briefing as a web edition, teaser email and phone push (all ready to switch on), scorecard and signals, beginner mode, theses, sector lenses, Swedish rates and FI registers, a public demo site, plus time limits on every report stage. See the [changelog](../CHANGELOG.md).
- **v0.1.0** released on 2026-12-02 (on-demand Markdown report).
- In **v0.2.0**: press releases in the report, `LLM_PROVIDER` setting, watchlist file with search by name, world markets, HTML report, memory of earlier news, email delivery, plus the weekly summary, at-a-glance table, price context, risk measures, "Coming up" and several fixes.
- Code cleanup from the backlog research (B1 to B4): faster, parallel data fetching; structured Gemini output; "AI outlook" naming and run-summary logging; the report saved as data and rendered with templates.
- Merged from the backlog research: new metrics (B5: EV/EBIT, gross profit to assets, ROIC, operating margin trend, 12-1 month momentum), insider purchases (B6) and short interest (B7) from Finansinspektionen's registers.
- Merged: the web edition for item 7 (site with weekly archive, sparklines, interactive charts, Sunday workflow with failure alert). It stays off until a publish target is chosen.

- Merged on 2026-12-17 as one batch (PR #61): the teaser email (B9), beginner mode (B10), weekly metric history with "What changed" (B11), scorecard and "Signals this week" (B12), web stock cards, thesis tracker (B16), balance sheet and cash measures (B19), earnings surprise and estimate revisions (B13), phone push through ntfy (B14), Riksbank rates panel (B21), Atom feed (B24, feed part), private holdings page (B22, local part), history dashboard (B23), sector lenses (B20), press release coverage check (B18) and stricter lint.

## Next

Candidates for **v0.4.0**; nothing is decided yet.

| Item | What it needs |
|------|---------------|
| Dividends | Built: what each stock pays, when, and whether it grows |
| Similar companies | Built: price, margin and growth next to companies in the same business |
| Test of the scorecard | Done: [what the 1 to 5 scores have been worth](scorecard-test.md) |
| Weekly tips with a track record | Built: buy and sell tips, scored the week after, [tested](tips-test.md). Next: also score them after three months, once enough weeks are stored |
| Results-day email | Done, off by default: set `RESULTS_DAY_ENABLED` ([setup](results-day.md)). Investor reports first, on 22 January |
| First look at newly added stocks | Built: shown once, the week a stock is new on the list; `weekly-close look TICKER` before adding it |
| The year in review | Built: comes by itself in the first report of January (3 January 2027 if this is in `main` by then); "This year" on every stock |
| Share splits | Built: a signal in the report, a reminder on the holdings page |
| AI texts on the stock cards | Built, see *Unreleased* in the [changelog](../CHANGELOG.md); shows once the `GEMINI_API_KEY` secret holds a free Gemini key ([setup](setup.md#optional-ai-features)) |
| Press releases for Swedencare and Protector Forsikring | Built: read from their own investor pages |

## Later / parked

- Insider purchases worth more attention than others: [45 rules and two models tested](insider-research.md), one model passed narrowly. Test it again from late 2027, on purchases made after 2026-12-23, before building on it.
- MFN as a third press-release source (B18), for companies not covered otherwise: needs a free personal feed from MFN, and nobody has asked for one. Nasdaq Nordic's feeds were checked and carry no company releases.

- US filings (SEC/EDGAR), Avanza support, finishing the Nasdaq Stockholm fetcher, Q&A beyond the CLI.

## Open questions

- **Public watchlist:** the scheduled run reads the watchlist from the private `WEEKLY_CLOSE_WATCHLIST` variable, but a public web edition still shows every stock on it; see the publish target choice.
