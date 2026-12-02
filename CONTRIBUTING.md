# Contributing to StrattonOakbot

This is a single-maintainer personal project. These are the conventions it follows.

## Setup and tests

```powershell
uv sync                                         # add --extra pdf for PDF extraction
uv run python -m unittest discover -s tests
```

Tests use the standard library `unittest`, must pass without an API key, and must not depend on live network responses. Scripts in `scripts/` are manual smoke checks that call real services.

## Language

English only: code, identifiers, comments, docs, reports and commit messages. The one exception is keyword lists used to match Swedish source text (e.g. Swedish press-release titles), which live in clearly named constants.

## Branches and pull requests

- `main` is protected and only changes through pull requests with passing CI.
- One branch per scoped change, named with a prefix: `feat/`, `fix/`, `refactor/`, `docs/`, `ci/`, `chore/`, `test/`.
- Keep pull requests small and merge them early; delete the branch after merging.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/): `type(scope): summary`, e.g. `feat(report): add world status section`. Use the body to explain why.

## Change levels

- **Green:** bug fixes, tests, refactors, docs and planned features within the agreed scope. Branch, PR, CI, merge.
- **Red:** anything that changes scope, adds a data source or service, could cost money, changes what is public, or deletes data. Write down the rationale and agree on it before building.

## Costs and secrets

The project must stay free to run: free APIs and free tiers only. Never commit API keys; use environment variables locally and GitHub Actions secrets in CI.

## Project status

[`docs/STATUS.md`](docs/STATUS.md) tracks what's in progress, what's next, what's parked and the decisions log. Update it in the same pull request as the change.
