# Results day: an email when a stock reports

`python -m weekly_close.results_day` sends one email when a stock on the watchlist has published its quarterly results, so they don't wait for Sunday. On other days it sends nothing.

## What the email says

- **Against expectations:** earnings per share and sales next to what analysts expected before the report.
- **Against last year:** sales, operating profit, net profit and earnings per share.
- **The share price:** the close on the day of the report against the close before it, next to the local index. American companies often report after the close, so for them it includes the day after.
- **From the report:** the figures at the top of the press release, as the company writes them, when it publishes on Cision or its own page is read (Swedencare and Protector); and a link to the release.

It gives no verdict. For investment companies such as Investor it leaves out sales and says to look for net asset value per share, because their profit mostly follows the value of what they own.

## When it arrives

The same evening when the numbers are there, otherwise an evening or two later. They come from Yahoo's quarterly statements, or from the press release, whichever is first. If there is nothing after a week, no email is sent and the weekly report covers it.

Yahoo replaces the analysts' estimates with the next quarter's once a company has reported. The runs on ordinary evenings therefore save them beforehand, so turn it on at least a day before the first report you want.

## Try it

```powershell
uv run python -m weekly_close.results_day --preview SECU-B.ST 2026-10-23   # the email for an earlier report
uv run python -m weekly_close.results_day --dry-run                        # what would be sent now
```

Both write `output/results_day.eml`, which opens in any mail program, and send nothing. A preview has no expected sales, since Yahoo no longer has them.

## Turn it on

`.github/workflows/results-day.yml` runs it on weekday evenings. It is **off by default**. Add the repository variable `RESULTS_DAY_ENABLED` with the value `true` (Settings > Secrets and variables > Actions > Variables). It uses the weekly report's watchlist and email settings:

| Setting | Kind | Purpose |
|---------|------|---------|
| `RESULTS_DAY_ENABLED` | variable | `true` turns the email on |
| `WEEKLY_CLOSE_WATCHLIST` | variable | The watchlist, one ticker per line |
| `WEEKLY_CLOSE_SMTP_USER`, `WEEKLY_CLOSE_SMTP_PASSWORD`, `WEEKLY_CLOSE_EMAIL_TO` | secrets | The email account and recipients |
| `WEEKLY_CLOSE_WEB_URL` | variable | Optional; adds a link to the web edition |

The saved estimates are kept in the workflow's cache rather than as an artifact, because anyone signed in to GitHub can download a public repository's artifacts. To check that it works, start it by hand under Actions > Results day: without *Send* it only checks.

## In the weekly report

The Sunday report says the same in two or three sentences for the stocks that reported during the week, under "Signals this week" and on their cards, whether or not this email is on. It compares with the estimates saved with the week before (`history/YYYY-WW.json`).

## Limits

- The report date is Yahoo's. If it moves, the email follows; if Yahoo has it wrong, the email can be late.
- Yahoo's earnings per share often leave out one-off items, as analysts do, so they can differ from the report's.
- Yahoo sometimes lacks the same quarter last year; those cells are left empty.
- Few analysts follow the smaller companies, so "expected" can be one or two people's view.
