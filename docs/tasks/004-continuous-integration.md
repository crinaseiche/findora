# T04: Continuous integration (GitHub Actions)

- **Status:** planned
- **Batch:** 1
- **Related ADRs:** [0002](../adr/0002-llm-provider-and-cost-policy.md), [0003](../adr/0003-controlled-agentic-development.md)

## Problem

The quality gates run only when someone remembers to run them locally. Nothing guarantees that a pushed branch passes ruff and pytest.

## Approach and why

A single GitHub Actions workflow, `.github/workflows/ci.yml`, triggered on `push` and `pull_request`. Its steps:
1. Check out the code.
2. Install uv with the official `astral-sh/setup-uv` action, with caching enabled.
3. `uv python install 3.14`
4. `uv sync --frozen`
5. `uv run ruff check .`
6. `uv run ruff format --check .`
7. `uv run pytest`

Other rules:
- The workflow gets **no secrets and no LLM API keys**, and explicitly sets `FINDORA_ALLOW_PAID_CALLS=0`.
- Permissions are minimal (`contents: read`).
- A `concurrency` group cancels superseded runs.
- T06 adds a PostgreSQL service container and sets `FINDORA_REQUIRE_DB_TESTS=1`, so database tests must run in CI rather than skip.

Before writing the workflow, confirm (read-only) that the remote is `github.com/crinaseiche/findora` and that the repository doesn't already have workflows that would conflict.

## Files and components affected

| File | Change |
|---|---|
| `.github/workflows/ci.yml` | New |
| `README.md` or `CLAUDE.md` | A note on CI and how to reproduce its steps locally |

## New concepts

GitHub Actions jobs and steps, the setup-uv action, lockfile-frozen installs (`uv sync --frozen` ≈ `composer install` with `composer.lock`, never `composer update`).

## Testing strategy

- **Locally:** run exactly the commands from the workflow. Check the workflow's YAML syntax with Python's YAML parser if it's available, otherwise check the structure by careful review.
- **Remotely:** a green run on GitHub needs a push, which **needs the owner's approval**.

## Acceptance criteria

1. `.github/workflows/ci.yml` runs ruff check, ruff format check and pytest on Python 3.14 using `uv sync --frozen`.
2. The workflow has no secrets and no API keys. Paid calls are explicitly disabled, and permissions are `contents: read`.
3. The same commands pass locally.
4. A green remote run is recorded **only after an approved push**. Until then the status is `done-pending-push`, and no claim is made that remote CI passed.
5. Review has no unresolved confirmed findings, and QA reports PASS on the criteria that can be verified locally.

## Out of scope

Deployment, Docker image publishing, coverage services, live LLM tests.

## Escalation points

**Pushing the branch to GitHub requires approval.**
