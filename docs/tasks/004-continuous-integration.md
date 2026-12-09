# T04: Continuous integration (GitHub Actions)

- **Status:** done (remote CI verified: run 48328102747)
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

## Implementation notes

- **Repository check (read-only, `gh api`):**
  - `crinaseiche/findora` is **public**, its default branch is `main`, Actions are enabled (`allowed_actions: all`), and it has 0 existing workflows, so nothing conflicts.
  - Because the repository is public, every log line and file in a commit is public too. This is one more reason the workflow gets no secrets.
- **Action versions** (latest releases, checked with `gh api`): `actions/checkout@v7` (v7.0.1), `astral-sh/setup-uv@v10` (v10.4.2). They are pinned to their major versions.
- `setup-uv` installs Python 3.14 through `python-version`, and caches uv downloads.
- **Local reproduction:** the workflow YAML parses (PyYAML), and `uv sync --frozen`, `ruff check`, `ruff format --check` and `FINDORA_ALLOW_PAID_CALLS=0 uv run pytest -rs` all pass (26 passed).
- **Remote run:** not executed. It needs a push, which needs the owner's approval. The status is `done-pending-push` until then.
- **Observation:** the T01 `PreToolUse` paid-call guard did not prompt on a command containing `FINDORA_ALLOW_PAID_CALLS=0`. Claude Code appears to read hook configuration when a session starts, so hooks added to `.claude/settings.json` during this session are not active yet. They are expected to work from the next session onward. Reported to the owner.
- **Review: APPROVE, 2 minor findings and 2 nits.**
  - **Fixed:** `persist-credentials: false` on checkout, since no step needs git credentials.
  - **Status handling (minor):** the status is set to `done-pending-push`, not `done`.
  - **Kept on purpose (nit):** unfiltered `push` + `pull_request` triggers. A push to a feature branch gets a CI run without opening a PR. The cost is a duplicate run when a PR comes from the same repository.
  - **No change needed (nit):** CLAUDE.md's `pytest -rs` matches `ci.yml`.

## Completion report

- **Status:** done-pending-push. A remote GitHub Actions run needs an approved push. **No claim is made that remote CI passed.**
- **Changed files:** `.github/workflows/ci.yml` (new), `CLAUDE.md` (CI note), `ROADMAP.md`, this spec.
- **Key code paths:** checkout (no persisted credentials) → setup-uv (Python 3.14, cache) → `uv sync --frozen` → `ruff check` → `ruff format --check` → `pytest -rs`, with `FINDORA_ALLOW_PAID_CALLS=0`, `contents: read` and no secrets.
- **Decisions:**
  - Actions pinned to their major versions (`checkout@v7`, `setup-uv@v10`).
  - Unfiltered `push` trigger, so feature branches get CI.
  - The Postgres service container is added in T06.
- **Quality gates:**
  - ruff check ✔
  - ruff format ✔
  - pytest: 26 passed
  - Workflow YAML parses.
- **Code review:** APPROVE, 2 minor findings and 2 nits.
  - `persist-credentials: false` was applied.
  - The status was set to done-pending-push.
  - The trigger nit was kept on purpose, with a reason.
  - The CLAUDE.md nit needed no change.
- **QA:** OVERALL PASS. AC1, AC2, AC3 and AC5 PASS. AC4 is NOT VERIFIABLE (pending push), as the spec anticipates. QA also ran the suite from a clean copy with no `.env`: 26 passed.
- **Open issues / skipped checks:**
  - The remote CI run is pending owner approval to push `feature/batch-1-foundation`.
  - The action versions are confirmed only by `gh api` release lookups until the first run.
- **Commit:** see `git log` (subject `T04: ...`).

## Post-push fix (2026-12-09, after the owner authorised the push)
- **The first remote run (48303456574) failed at job setup:** "Unable to resolve action `astral-sh/setup-uv@v10`, unable to find version `v10`".
- **Cause:** T04 assumed a moving `v10` major tag. astral-sh's latest release is `v10.4.2`, but the newest major tag it publishes is `v7`. The version was never checked against the real tags. That was an implementer error, and only a real run could reveal it.
- **Fix:** pinned the exact release, `astral-sh/setup-uv@v10.4.2`. The tag was verified through the GitHub API, along with the action's `python-version` and `enable-cache` inputs. `actions/checkout@v7` exists.

## Remote CI verification (2026-12-09)
- **GitHub Actions run 48328102747** on commit `0818b65` (branch `feature/batch-1-foundation`): **success**.
  - ruff check ✔, ruff format --check ✔
  - `pytest -rs`: **388 passed, 0 skipped**, including all 7 `tests/db` tests, against the `postgres:17` service with `FINDORA_REQUIRE_DB_TESTS=1`.
- **Earlier failed runs:** 48303456574 (`setup-uv@v10` does not exist) and 48303591121 (ruff `EXE001` on the hook scripts). Both were fixed; see the T04 and T06A specs.
