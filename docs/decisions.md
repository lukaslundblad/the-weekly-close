# Decisions

Product and technical decisions, newest first, with the reasoning behind them.

| Date | Decision | Why |
|------|----------|-----|
| 2026-12-05 | Stocks are fetched four at a time, and each symbol's `yf.Ticker` and `.info` are shared within one run (`weekly_close.yahoo.run_cache`) | `.info` was fetched up to four times per stock; a small pool cuts run time without looking like a burst to Yahoo. Nothing is cached outside a run, so one-off calls and tests always see fresh data |
| 2026-12-04 | Gains are blue, losses orange, in charts and the HTML report | Green/red is unreadable for the most common colour blindness; blue/orange works for it and matches the design mockup |
| 2026-12-04 | Press releases are found by searching Cision for the company name (from yfinance) and keeping only the issuer whose URL slug best matches that name; no match means no press releases | Cision's search matches any release that mentions the name, so results mix in partners and peers; per-company RSS URLs return the global feed. Showing nothing beats showing another company's news |
| 2026-12-04 | A market move is flagged as large when it exceeds 2.5 times that market's own typical move (standard deviation of daily changes over six months, scaled to the horizon); yields are measured in basis points | A fixed threshold such as 2% flags oil every other week and almost never the S&P 500; relative to each market's usual swings, a flag means the same thing everywhere |
| 2026-12-04 | The watchlist lives in `watchlist.txt` (ticker, optional name, `#` comments), not the database; an existing database watchlist is moved to the file once | A text file can be edited by hand or on GitHub, shows up in diffs, and is readable by the scheduled run, which has no local database. Not committed yet: making it public is a separate decision |
| 2026-12-04 | The two-minute summary is rule-based, not written by the LLM | It must be right every week and work without a key; the LLM's job stays the per-stock outlook |
| 2026-12-04 | AI answers are cached for 24 hours by exact prompt; only report generation opts in | The free tier has daily limits and re-running a report with unchanged prices should not spend them. Keyed on the full prompt, so any changed number or prompt wording asks the model again |
| 2026-12-04 | Seen-news memory is a JSON file (path set by `WEEKLY_CLOSE_STATE_PATH`), not the SQLite database; the first run marks nothing as new | A cloud run starts from a fresh checkout, and one small text file is easy to cache or commit between runs. On the first run everything would be "new", which says nothing |
| 2026-12-04 | Email is sent as plain text with the Markdown report and charts attached, through SMTP over SSL with a Gmail app password from environment variables | Free, no new service or dependency; works today before the HTML report exists, which will later become the email body |
| 2026-12-04 | The first HTML report is rendered from the Markdown report with Python-Markdown (free, pure Python) | One source of truth for both formats while the layout settles; structured cards (TL;DR, sparklines) can replace the conversion step by step |
| 2026-12-02 | The project is named **The Weekly Close** (repository `the-weekly-close`, package `weekly_close`, command `weekly-close`) | The name says what it is: a calm summary of the week's close, read like a weekly publication |
| 2026-12-02 | Code lives in one package, `src/weekly_close`; generated files go to `output/` | Generic top-level packages (`db`, `news`, `reports`) collide with other installed packages, and generated reports don't belong in the code tree |
| 2026-12-02 | The report becomes a desktop-first HTML page in a newspaper-style layout | Markdown can't do columns, colour or compact cards; the report is read on a computer. Phone layout is later |
| 2026-12-02 | The report gives takeaways and things to watch, never buy/sell/hold calls | An automated summary shouldn't present itself as investment advice |
| 2026-12-02 | Weekly cadence, ready Sunday ~07:30 Stockholm time, delivered as a GitHub Pages page and an email | Markets are closed at the weekend, so a Sunday report covers the full week and nothing changes before Monday's open |
| 2026-12-02 | The watchlist may live in the public repository | The scheduled run needs it; revisit if it should become private |
| 2026-12-02 | The LLM provider is a setting; Gemini's free tier is the default and a deterministic rule-based summary is the fallback | The project must be free to run; free tiers are unreliable at peak times, so the report must still complete without the LLM |
| 2026-12-02 | English only for code, comments, docs and reports | One language for all readers; Swedish appears only in keyword lists that match Swedish source text |
| 2026-12-02 | `main` changes only through pull requests with passing CI | Keeps `main` releasable and the history reviewable |
| 2026-12-02 | Everything must be free to run | A personal project should not have running costs: free APIs, free tiers, GitHub Actions and Pages |
