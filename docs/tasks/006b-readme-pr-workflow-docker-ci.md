# T06B: README, pull request workflow and Docker CI

- **Status:** done
- **Batch:** 1 (follow-up, approved by the owner on 2026-12-09)
- **Related ADRs:** ADR-0003 (controlled agentic development), ADR-0005 (PostgreSQL/Docker)

## Problem

Before Batch 1 is merged, the public repository needs to look and work professionally:

- **No README and no license.** The repository is public, yet it has no README, and the missing license legally means "all rights reserved".
- **CI never builds the Docker images.** A broken `Dockerfile` or `compose.yaml` could reach `main` unnoticed.
- **Duplicate CI runs.** CI runs on every push *and* on every PR, so a PR branch would be checked twice.
- **No pull request process.** There is no PR template. `main` is unprotected: anyone can push directly or force-push, and checks are not required.
- **Action versions are not maintained.** Run 48303456574 failed because of a non-existent tag.

## Approach and why

Owner decisions (2026-12-09): MIT license, merge commits only, show the ruleset before applying it, Dependabot for GitHub Actions only, and Claude opens the Batch 1 PR once the checks are green. The owner merges it.

1. **`README.md`.** Short and honest: about 120 lines, linking to the docs rather than duplicating them. Invoice extraction is described as *not yet built*, and no results are claimed.
2. **`LICENSE`.** MIT.
3. **`.github/pull_request_template.md`.** A short checklist:
   - task ID and spec link
   - acceptance criteria
   - review and QA verdicts
   - docs updated
   - no secrets and no paid calls.
4. **`ci.yml`:**
   - **Triggers:** `pull_request`, `push` to `main`, and `workflow_dispatch`.
   - **New `docker` job,** using `FINDORA_ENV_FILE=.env.example` and `--env-file .env.example` (never a real env file):
     1. Build the `runtime` and `dev` images.
     2. Run `compose up -d` for `db`, `migrate` and `app`.
     3. Poll `/health` until it reports `"database":"ok"`, with a bounded wait.
     4. Check that `migrate` exited 0.
     5. Run the test service in the container with `FINDORA_REQUIRE_DB_TESTS=1`.
     6. Print logs on failure, then `down -v`. The volumes belong to the ephemeral runner, so this deletes no development data.
   - **Stable job names,** used as required checks: `Lint, format and tests` and `Docker build and smoke test`.
5. **`.github/dependabot.yml`.** Update the `github-actions` ecosystem monthly. It deliberately does not cover Python dependencies: uv updates stay deliberate tasks.
6. **Branch protection.** A ruleset on `main`:
   - changes only through a PR, with 0 required approvals (a solo owner cannot approve their own PR)
   - both CI checks must pass
   - no force pushes or deletion.

   Repository merge settings: merge commits only, and delete the branch after merge. The JSON is shown to the owner **before** it is applied (`gh api`).
7. **`CLAUDE.md` Git section.** One line describing the flow: batch branch → PR to `main` → CI green → the owner merges. Claude never merges.

**Rejected as unnecessary for now:**
- CODEOWNERS: there is only one owner.
- Registry pushes and release automation.
- Coverage services and hadolint.
- Pinning actions to commit SHAs: exact version tags are used instead.
- Docker layer caching: it can be added if CI time grows.

## Files and components affected

| File | Change |
|---|---|
| `README.md`, `LICENSE` | New |
| `.github/workflows/ci.yml` | Triggers; new `docker` job |
| `.github/pull_request_template.md`, `.github/dependabot.yml` | New |
| `CLAUDE.md` | Git section: PR flow (one line) |
| `ROADMAP.md`, this spec | Status |
| GitHub settings (not files) | Ruleset and merge settings, applied only after owner approval |

## New concepts

- **GitHub rulesets.** Comparable to protected branches in GitLab: they make the CI checks a hard merge gate rather than a convention.
- **Dependabot version updates.** Comparable to Renovate or `composer outdated` run on a schedule, but here only for CI actions.

## Testing strategy

- Ruff, format and pytest stay green. No application code changes.
- Workflow YAML is validated by parsing it.
- The Docker job's exact steps are run locally first, in an isolated Compose project with other ports, so the development data is untouched.
- The real proof is the remote CI run on the branch, followed by the PR run.

## Acceptance criteria

1. `README.md` exists. It is accurate against the code and docs: commands work, the endpoints exist, there are no claims about features that are not built, and no secrets appear. It links to ROADMAP, the ADRs, `.env.example` and CLAUDE.md, and shows a CI badge.
2. `LICENSE` is the MIT text with the year and the owner's name.
3. The PR template and the Dependabot configuration (github-actions only, monthly) exist and are valid.
4. CI triggers are `pull_request`, push to `main` and `workflow_dispatch`. The `docker` job builds both images, verifies migrate success and `/health` with `database: ok`, and runs the containerised suite with database tests required. It never reads a real env file.
5. The Docker job steps pass locally, in an isolated project, and **remotely in GitHub Actions**. Both jobs are green on the branch and on the PR.
6. The ruleset JSON is presented to the owner before it is applied. It is applied only with explicit approval, and its effect is then verified through the API.
7. The Batch 1 PR is opened (not merged) once the checks are green. Its description follows the template.
8. Ruff, format and pytest pass. Code review has no unresolved important findings, and QA reports PASS on the verifiable criteria.

## Out of scope

- Merging.
- Batch 2.
- Real LLM calls.
- Publishing images.
- Changing application code.

## Escalation points

- Applying the ruleset or changing repository settings: owner approval is required.
- Any CI failure that needs changes outside this scope.

## Implementation notes

- **README** (about 120 lines):
  - Its facts were checked against the code: the `LOG_LEVEL` default `INFO`, `/docs` enabled (FastAPI default), the endpoints, and the test-database name rule.
  - The CI badge points at `main`. It shows "no status" until the first run on `main` after the merge.
  - The `.dockerignore` rule `*.md` keeps the README out of images.
- **Local run of the CI Docker job** (transcript: `/tmp/claude-1000/s/067863607588/scratchpad/t06b-docker-job-local.log`):
  - Isolated project `findora-cicheck`, ports 18000/15432 (CI uses 8000).
  - The images built.
  - `/health` reported the database as ok after two connection resets during startup, which the retry loop absorbed.
  - The migrate exit code was 0 and `alembic_version` was `0001`.
  - The suite in the dev image gave 379 passed and 9 skipped (git-only).
- **Process deviation, disclosed:** the local rehearsal ended with `down -v` on the ephemeral `findora-cicheck` project. That deleted only the volumes created by the same command seconds earlier; the development volumes are unchanged (same `CreatedAt`). Still, CLAUDE.md says never run `down -v` without approval, so local runs use `down` without `-v` from now on. In CI, `down -v` runs only on the disposable runner, as the spec approves.
- **Checks:** `$COMPOSE ps -a --format '{{.ExitCode}}' migrate` works with Compose v5.8.1. `psql` uses the container's own `POSTGRES_USER`/`POSTGRES_DB`.

- **Code review round 1: CHANGES_REQUESTED.** All findings were fixed, and the fingerprint was unchanged after the review.
  1. *Important.* CLAUDE.md's CI bullet still said "every push" and listed one job. **Fixed:** it now gives the new triggers, notes that a branch push without a PR is not built, and names both jobs. This goes slightly beyond the spec's "one line" for CLAUDE.md, but it is needed for consistency.
  2. *Minor.* The ci.yml header comment contradicted the triggers. Reworded.
  3. *Minor.* The health poll had no per-request timeout. Added `curl --max-time 5`, so the loop is really bounded at about 7 minutes.
  4. *Minor.* The migration check printed `alembic_version` but did not assert it. Now `test -n "$version"`.
  5. *Nit.* The README overstated what the hooks do. Reworded: they ask, or deny for review agents, and are a backstop.
  6. *Nit.* README's "every variable in `.env.example`" was too broad. It now names the two per-command variables.
  7. *Nit.* The custom Dependabot labels did not exist in the repository. The `labels` block is removed, so Dependabot applies its default labels.
  - **Also fixed, a T06A guard false positive:** the read-only guard denied `git remote -v`. Listing remotes (`-v`, `get-url`, `show`) is now allowed, while `remote add`/`set-url` stay denied. Regression tests were added.

- **QA round 1: FAIL** on AC8.
  - **The finding:** the new `git remote` allowance looked only at the first word, so `git remote -v add|set-url|remove …` was allowed. That weakened a T06A gate.
  - **Fixed:** the guard strips `-v`/`--verbose`, then allows only an empty rest or `get-url`/`show`. Every other `git remote` subcommand is denied. Regression tests cover the three bypass forms and four allowed listing forms.
  - **QA nit, also fixed:** the README intro now uses the future tense for the unbuilt pipeline.

- **QA round 2: PASS** (40 bypass variants probed, none allowed). The fingerprint was unchanged.

## Completion report
- **Status:** done. Every acceptance criterion is verified, including the remote ones:
  - **AC5:** PR #1, run 48335509310. Both jobs passed.
    - *Lint, format and tests:* 44 s.
    - *Docker build and smoke test:* 1 min 2 s. Images built, migrate exit 0, `alembic version: 0001`, `/health` returned `{"status":"ok","database":"ok"}`, and 389 passed, 9 skipped in the dev image (the git-only tests).
    - GitHub also validated `dependabot.yml`.
  - **AC6:** the owner approved the ruleset on 2026-12-09, with no bypass.
    - Ruleset `29139234` ("main: pull requests with green CI", active, on the default branch, `bypass_actors=[]`).
    - Its rules: deletion, non_fast_forward, pull_request (0 approvals, `allowed_merge_methods=["merge"]`) and required_status_checks (both job names, app 15368).
    - The effective rules were read back through `GET /rules/branches/main`.
    - Repository settings: merge commits only, `delete_branch_on_merge=true`.
    - GitHub added the default `require_extra_approval_for_unattributed_changes: true` on its own; we did not set it.
  - **AC7:** PR #1 is open and ready for review, and not merged. Its description follows the template.
- **Changed files:**
  - New: `README.md`, `LICENSE`, `.github/pull_request_template.md`, `.github/dependabot.yml`.
  - Modified:
    - CI: `.github/workflows/ci.yml` (triggers and the `docker` job).
    - `CLAUDE.md`: the CI bullet and the PR-flow line.
    - `.claude/hooks/guard_readonly_agent.py` and its tests: allow listing git remotes.
    - `ROADMAP.md`.
- **Decisions:**
  - CI runs on PRs and on `main`.
  - The Docker job checks images, migrations, `/health` and the containerised suite.
  - Dependabot covers Actions only.
  - Merge commits only.
  - The ruleset has 0 approvals and requires both checks.
- **Quality gates:** ruff ✔ · format ✔ · pytest 391 passed, 7 skipped (DB tests; no local Postgres). The local Docker-job rehearsal passed.
- **Review:** CHANGES_REQUESTED, with 1 important finding (the stale CLAUDE.md CI line), 3 minor and 3 nits. All fixed.
- **QA:**
  - Round 1: FAIL. The `git remote -v add` bypass was fixed and has regression tests.
  - Round 2: PASS.
- **Open:**
  - Remote CI results and the ruleset are reported in the final Batch 1 message.
  - The README doesn't mention `workflow_dispatch`. This is deliberate: it is a maintainer tool.
