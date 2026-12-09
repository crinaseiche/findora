# T05: Docker and Docker Compose (app + PostgreSQL)

- **Status:** done
- **Batch:** 1
- **Related ADRs:** ADR-0005 (relational database, created in this task)

## Problem

There is no reproducible environment. PostgreSQL (the decision is recorded in ADR-0005) needs to run locally, in tests and in demos. Docker is being introduced early rather than at the end, so environment problems show up sooner.

## Approach and why

**Multi-stage `Dockerfile`**, based on the official uv image for Python 3.14:
- **`base` stage:** installs the locked dependencies (`uv sync --frozen --no-install-project`) first, then copies the source, so the dependency layer stays cached between builds.
- **`dev` stage:** adds the dev group (pytest, ruff) and the `tests/` folder. It is used for running tests in a container.
- **`runtime` stage:** no dev dependencies, runs as a non-root user, `CMD uvicorn findora.main:app --host 0.0.0.0 --port 8000`.

**`compose.yaml`:**
- **`db`:** `postgres:17`, with a `pg_isready` healthcheck and a named volume `pgdata`. The credentials are development-only values, overridable from `.env`. Port 5432 is published only on `127.0.0.1`.
- **`app`:** built from the `runtime` stage, `depends_on: db: condition: service_healthy`. It reads `.env` if the file exists (`required: false`), publishes port 8000 on `127.0.0.1`, and gets a named volume `documents` at `/data/documents` for future storage.
- **`test`** (profile `test`): built from the `dev` stage, runs `uv run pytest`, depends on a healthy `db`, and has `FINDORA_TEST_DATABASE_URL` and `FINDORA_REQUIRE_DB_TESTS=1` set.

**Other files:**
- `.dockerignore` keeps `.env`, `.venv`, caches, `.git` and `.claude` out of the build context. This also means **secrets never get baked into an image**.
- `.env.example` documents `POSTGRES_*`, `DATABASE_URL` and `FINDORA_TEST_DATABASE_URL`, all with empty or dev-only placeholder values.

**Why PostgreSQL (ADR-0005):**
- JSONB for raw LLM outputs
- solid concurrency
- `langgraph-checkpoint-postgres` support
- pgvector later for Stage 2, in the same database.

SQLite is simpler, but it handles concurrent writers poorly and would leave Stage 2 without a natural path.

## Files and components affected

| File | Change |
|---|---|
| `Dockerfile`, `.dockerignore`, `compose.yaml` | New |
| `.env.example` | New variables (no real secrets) |
| `docs/adr/0005-postgresql.md` | New ADR |
| `CLAUDE.md` | Docker commands |

## New concepts

- **Multi-stage builds with uv.** Similar to a PHP-FPM Dockerfile with a `composer install --no-dev` production stage.
- **Compose healthchecks and `depends_on` conditions.**
- **Compose profiles**, used for an on-demand test container.

## Testing strategy

- `docker compose config` validates the file.
- `docker compose build` builds the `runtime` and `dev` targets.
- `docker compose up -d db app` brings both services up. `curl http://127.0.0.1:8000/health` returns `{"status":"ok"}` with no API keys set.
- `docker compose run --rm test` runs the full test suite inside the container.
- `docker compose down` stops everything. The `-v` flag is not used without approval.

## Acceptance criteria

1. `docker compose config` succeeds, and the `runtime` and `dev` images both build.
2. `docker compose up` gives a healthy `db` and an `app` that answers `GET /health` with 200, with no LLM keys configured.
3. `docker compose run --rm test` runs the test suite, and it passes.
4. The runtime image runs as a non-root user and contains no dev dependencies and no `.env`.
5. Published ports are bound to `127.0.0.1`, and the dev credentials are clearly marked as development-only.
6. ADR-0005 exists, and CLAUDE.md documents the Docker commands.
7. Review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

The database schema and SQLAlchemy (T06), production deployment, TLS.

## Escalation points

- Docker is unavailable, or image pulls fail.
- No official uv image exists for Python 3.14 (a different base image needs approval).
- Any `down -v` or volume deletion.

## Implementation notes

- **Base image:**
  - `python:3.14-slim`, with the pinned uv binary copied from `ghcr.io/astral-sh/uv:0.13.9` (the pattern uv's own Docker documentation recommends). The uv version matches the local install.
  - Dependencies install in their own layer (`--no-install-project`), and the package is then installed non-editable.
  - The `runtime` stage runs as user `findora` (uid 1000). The `dev` stage adds the dev group and `tests/`, with `CMD pytest -rs`.
- **Test database:** `docker/postgres/init/01-create-test-database.sql` creates `findora_test` the first time the volume is initialised. This file was added beyond the original spec table, because separate test and dev databases are required by T06.
- **Secrets handling (found during implementation):**
  - Compose automatically reads the project `.env` for variable interpolation.
  - `docker compose config` prints resolved `env_file` values, so it would expose API keys.
  - The fix has two parts:
    - The app's `env_file` path is `${FINDORA_ENV_FILE:-.env}`.
    - Verification commands use `FINDORA_ENV_FILE=.env.example` together with `--env-file .env.example`, so they never read real secrets.
  - `.dockerignore` excludes `.env` and `.env.*` (except `.env.example`) from the build context.
  - The `test` service gets no `env_file` at all.
- **Ports:** both are bound to `127.0.0.1` and can be overridden (`POSTGRES_HOST_PORT`, `APP_HOST_PORT`).
- **Verification run** (Docker commands run outside the sandbox, because the sandbox blocks the Docker socket):
  - `FINDORA_ENV_FILE=.env.example docker compose --env-file .env.example config --quiet` → OK. `FINDORA_ENV_FILE` was exported in the shell for every Docker command in this run.
  - `build app test` → both images built
  - `up -d db app` → `db` healthy, and `GET http://127.0.0.1:8000/health` → 200 `{"status":"ok"}`
  - `--profile test run --rm test` → 26 passed
  - **Runtime image:** user `findora`, no pytest or ruff installed, no `/app/.env`.
  - `psql` lists the `findora` and `findora_test` databases.
  - `down` was run without `-v`, so the volumes are kept.
- **Review round 1: CHANGES_REQUESTED.**
  1. *Important.* The CLAUDE.md rule for `docker compose config` left out `FINDORA_ENV_FILE`. Followed literally, Compose would fall back to the real `.env` and print its keys. **Fixed:** the rule now requires `FINDORA_ENV_FILE=.env.example` **and** `--env-file .env.example`, plus `--quiet`. `FINDORA_ENV_FILE` is deliberately *not* added to `.env.example`, because a copied `.env` would then point the app at the example file. The suggestion to add a `PreToolUse` hook backstop for `compose config` was **not** applied: changing `.claude/hooks` needs the owner's approval, so it is listed as a suggestion in the batch report.
  2. *Minor.* The CLAUDE.md configuration section didn't mention the Compose and database variables. **Fixed.**
  3. *Minor.* `DATABASE_URL` in `.env.example` must be kept in sync with `POSTGRES_HOST_PORT` and the credentials. **Fixed** with a comment.
  4. *Nit.* The dev stage ran `chown -R /app`, which copied the whole venv into a new layer. **Fixed:** `COPY --chown` for `tests/`, plus a non-recursive `chown /app`.
- **Review round 2: APPROVE.**
  - *Minor:* `pg_isready` over the Unix socket could report healthy during first-time init, before the test database existed. **Fixed:** the healthcheck now uses TCP (`-h 127.0.0.1`), with `start_period: 10s`.
  - *Nit:* the verification command recorded in these notes now shows the safe form.
- **QA round 1: FAIL, with no defects found.** The QA agent could not reach the Docker socket from the sandbox, and the auto-mode classifier (correctly) refused to let a subagent bypass the sandbox. AC1–4 and AC7 were therefore NOT VERIFIABLE.
- **Docker evidence for QA round 2:** the implementer re-ran the full Docker verification after the final compose change and saved the transcript, including SHA-256 hashes of `Dockerfile`, `compose.yaml`, `.dockerignore` and the init SQL, to `/tmp/claude-1000/s/067863607588/scratchpad/t05-docker-verification.log`. Results:
  - config OK, both images built
  - db healthy (TCP healthcheck), `/health` 200
  - container tests: 26 passed
  - runtime image: uid 1000, no pytest or ruff, no `.env`
  - ports on 127.0.0.1
  - `findora_test` database exists
  - `down` without `-v`

  **Limitation:** these Docker results were produced by the implementer, not independently by QA.
- **Not exercised:** the fresh-volume initialisation path of the new TCP healthcheck. That would need deleting the existing `pgdata` volume, which is destructive and needs approval.

## Completion report

- **Status:** done
- **Changed files:**
  - New: `Dockerfile`, `.dockerignore`, `compose.yaml`, `docker/postgres/init/01-create-test-database.sql`, `docs/adr/0005-postgresql.md`.
  - Modified: `.env.example`, `CLAUDE.md` (Docker and configuration sections), `docs/adr/README.md`, `ROADMAP.md`, this spec.
- **Key paths:**
  - Image stages: `base` (locked dependencies, then the non-editable package) → `runtime` (non-root uvicorn) or `dev` (adds the dev group and tests; `pytest -rs`).
  - Compose: `db` (postgres:17, TCP healthcheck, `pgdata` volume, test DB created by the init script) ← `app` (runtime image, env file `${FINDORA_ENV_FILE:-.env}`, `documents` volume) and `test` (profile `test`; no env file; `FINDORA_REQUIRE_DB_TESTS=1`).
- **Decisions:**
  - PostgreSQL 17 (ADR-0005).
  - uv binary pinned via `COPY --from`.
  - Verification runs never read `.env`, enforced through `FINDORA_ENV_FILE` plus `--env-file .env.example`.
  - Ports bound to localhost.
- **Quality gates:**
  - ruff check ✔
  - ruff format ✔
  - host pytest: 26 passed
  - container pytest: 26 passed
  - `compose config --quiet` ✔
  - both images built
  - `/health` 200
- **Code review:**
  - Round 1: CHANGES_REQUESTED. 1 important finding (the unsafe `compose config` guidance), 2 minor findings and 1 nit. All fixed.
  - Round 2: APPROVE. 1 minor finding (healthcheck over the Unix socket) and 1 nit. Both fixed.
- **QA:**
  - Round 1 found no defects but couldn't reach the Docker socket.
  - Round 2: OVERALL PASS, AC1–7. AC1–4 rest on implementer-produced Docker evidence, matched to the current files by hash.
- **Open issues / skipped checks:**
  - The Docker criteria were not reproduced independently by QA, because of the sandbox.
  - The fresh-volume init path of the TCP healthcheck was not exercised (that needs deleting `pgdata`).
  - **Suggestion for the owner:** extend the paid-call/secret guard hook to catch `docker compose config` run without `FINDORA_ENV_FILE`. This needs approval because it changes `.claude/hooks`.
- **Commit:** see `git log` (subject `T05: ...`).
