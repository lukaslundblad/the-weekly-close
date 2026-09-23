# Contributing to StrattonOakbot

Thank you for improving StrattonOakbot. This document covers contribution workflow, coding standards, testing, and special guidelines for AI agents or automated tools that edit the repository.

## Quick start

- Run unit tests from the project root (Windows PowerShell example):

```powershell
cd StrattonOakbot
uv run python scripts/run_tests.py
```

- Install optional PDF support:

```powershell
python -m pip install .[pdf]
```

## Branching & commits

This project is currently maintained by a single developer. By default we do not require pull requests for small changes — work is committed directly on a short-lived feature branch and merged into `main` when ready. For collaborative work or when more reviewers are involved, use a standard PR workflow.

- Create a short-lived branch for each change: `feature/<short-desc>` or `fix/<short-desc>`.
- Keep commits small and focused.
- Commit message format: `area: short summary` (e.g. `reports: ensure analyst notes placeholder`).

## Code style

- Use clear, well-named variables and avoid single-letter names unless in small scopes.
- Preserve existing project style (type hints where present, readable functions, no unrelated reformatting).
- Add unit tests for behavior changes and run the test suite before opening a PR.

## Tests

- Add tests to the `tests/` folder using standard `unittest`.
- Run the full suite before pushing. Use `uv run python scripts/run_tests.py` to run tests in the repository environment.

## LLM / API keys

- Do NOT store API keys or secrets in the repo. Use environment variables (`GOOGLE_API_KEY` or `GEMINI_API_KEY`) or a secret manager.
- When running code that calls LLM APIs, ensure keys are set in your environment and not committed.

## Red / Green rules for automated edits (and developer workflow)

To make fast, automated edits predictable and safe, follow a simple "red/green" policy:

- Green changes: Small, reversible, low-risk edits allowed to be applied directly on a short-lived branch and merged to `main` without code review. Examples:
	- Comment/docstring text changes (non-functional)
	- Minor formatting and whitespace fixes
	- Updating documentation files

- Red changes: Higher-risk or behavior-changing edits that require confirmation before merging. Always open a branch and either run a quick review cycle or ask for explicit approval. Examples:
	- Changes that alter detection keywords, scraping heuristics, or LLM prompt behavior
	- Adding or modifying code that touches data persistence, DB schemas, or network calls
	- Any change that removes or modifies external secrets or credentials handling

Rules to follow:

1. If in doubt, treat the change as Red and request confirmation.
2. For Green changes, the actor (human or automated) must still run tests and update the TODO list.
3. For Red changes, include a short rationale, test plan, and a rollback plan in the changelog or commit message.
4. Never commit secrets or API keys. Document how to configure them locally instead.

This policy supports single-developer speed while providing safety for behavioral changes.

Important: I will NOT perform commits or create branches without your explicit instruction. If a commit or branch is required, you must say so explicitly (e.g., "please commit"). Automated agents should only prepare patches and run tests unless you authorize commits.

## Single-developer workflow (no PRs required)

Because you are the sole developer, the default workflow is:

1. Create a feature branch `feature/<short-desc>`.
2. Make small, focused commits.
3. Run the full test suite and ensure all tests pass.
4. Merge to `main` when satisfied.

If you prefer a PR-like checkpoint for major or Red changes, create a branch and open a PR locally (or use a draft PR) and treat it as a staging/approval step.

## Logging work and changelog entries

- For every merged change, add a short status log entry in `PROJECT_PLAN.md` under "Status Log" for major changes.
- For Red changes, include the test run summary and rollback instructions.

---

Questions for you to confirm preferences (answer each briefly):

1. For Green changes, do you want me to commit directly to `main` (fast), or always use a short-lived branch and then merge? (answer: `direct` or `branch`)
2. For Red changes, who gives explicit approval? (answer with a name — default: you)
3. Do you want automated agents (me) to open local branches and commit, or just apply patches in the workspace and wait for your signal to commit? (answer: `auto-commit` or `patch-only`)
4. Any additional rules to add to the Red/Green lists?

Answering these lets me enforce the right workflow automatically.

## CI and future work

- The project does not yet include CI. Add a minimal workflow that runs `uv run python scripts/run_tests.py` on PRs when you add CI.

## Contacts

- Repo maintainer: (add your contact or handle here)

Thanks for contributing — small, test-covered PRs are easiest to review and merge.
