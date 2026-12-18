# Contributing to The Weekly Close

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
- This is a high-tempo project with fast CI/CD: the goal is to deliver as much as possible. CI (tests, lint, build) is what keeps it safe.
- Claude tests everything itself before handing over: tests and lint, then every output rendered and screenshotted (`scripts/demo_edition.py` gives offline demo weeks). The maintainer only looks at the finished result, with screenshots, and is never handed a manual test checklist.
- Open pull requests are batched: they are squashed together into one integration branch with one pull request to `main`. The maintainer tests that branch, and it is merged in one go when it works, instead of reviewing and testing each small change on its own. Delete the branches after merging.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/): `type(scope): summary`, e.g. `feat(report): add world status section`. Use the body to explain why. Commits written with an AI assistant end with a `Co-Authored-By:` trailer naming it (for Claude: `Co-Authored-By: Claude <noreply@anthropic.com>`), so the history shows honestly who wrote what.

## Change levels

- **Green:** bug fixes, tests, refactors, docs and planned features within the agreed scope. Branch, PR, CI, merge.
- **Red:** anything that changes scope, adds a data source or service, could cost money, changes what is public, or deletes data. Write down the rationale and agree on it before building.

## Costs and secrets

The project must stay free to run: free APIs and free tiers only. Never commit API keys; use environment variables locally and GitHub Actions secrets in CI.

## Keeping docs current

Update these in the same pull request as the change:

- [`docs/roadmap.md`](docs/roadmap.md): what's in progress, next and parked.
- [`docs/decisions.md`](docs/decisions.md): product and technical decisions, with the reasoning.
- [`CHANGELOG.md`](CHANGELOG.md): user-visible changes, under *Unreleased*.
