# T05: Docker and Docker Compose (app + PostgreSQL)

- **Status:** planned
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
