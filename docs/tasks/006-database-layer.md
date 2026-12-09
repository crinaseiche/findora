# T06: Database layer (SQLAlchemy 2.0 and Alembic)

- **Status:** done (remote CI verified: run 48328102747)
- **Batch:** 1
- **Related ADRs:** [0005](../adr/0005-postgresql.md)

## Problem

Stage 1 has to persist documents, extraction runs, invoices, validation issues and corrections. There's no database access layer, no migrations and no database test infrastructure yet.

## Approach and why

- **SQLAlchemy 2.0** with typed declarative models (`Mapped[...]`, `mapped_column`) and a `psycopg` 3 driver. It is the most widely used Python ORM and has full static typing.
- **Alembic** for versioned migrations. Migrations are written by hand and reviewed. Autogenerate is used only as a draft.

**Code layout:**
- `src/findora/persistence/`:
  - `db.py`: `create_engine_from_settings()`, a `sessionmaker`, and a FastAPI dependency `get_session()` that yields one session per request and closes it afterwards.
  - `models.py`: `Base` (`DeclarativeBase`) and the first model, `Document`.
  - `repositories.py`: `DocumentRepository` with `add()`, `get()` and `get_by_sha256()`.
- **`Document` table:**
  - `id` (UUID primary key)
  - `original_filename`
  - `sha256` (unique, 64 characters)
  - `storage_path`
  - `content_type`
  - `size_bytes`
  - `page_count` (nullable)
  - `uploaded_at` (timestamptz, server default `now()`)
- **Settings:** `DATABASE_URL` is optional, so the app still starts without a database.
- **`/health`** adds a `"database"` field with `"ok"`, `"unavailable"` or `"not_configured"`. `"status": "ok"` keeps its current meaning (the process is alive), so the change is additive.

**Test database strategy:**
- `FINDORA_TEST_DATABASE_URL` points to a dedicated test database (never the dev database).
- A session-scoped fixture runs `alembic upgrade head`. Each test runs inside a transaction that is rolled back afterwards.
- If the URL is missing or the database can't be reached:
  - the database tests are **skipped with an explicit reason**
  - **but** when `FINDORA_REQUIRE_DB_TESTS=1` is set (in CI and in the Docker `test` service), they **fail** instead.

**Wiring:**
- CI (`ci.yml`) gets a `postgres:17` service container and sets both variables.
- The Docker `test` service already has them (T05).

## Files and components affected

| File | Change |
|---|---|
| `pyproject.toml`, `uv.lock` | `sqlalchemy`, `alembic`, `psycopg[binary]` (pre-approved) |
| `src/findora/persistence/{__init__,db,models,repositories}.py` | New |
| `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_create_documents.py` | New |
| `src/findora/config.py` | Adds `database_url` |
| `src/findora/api/health.py` | Additive `database` field |
| `tests/conftest.py`, `tests/db/test_document_repository.py`, `tests/test_health.py` | DB fixtures and tests |
| `.github/workflows/ci.yml` | Postgres service and the DB test environment variables |
| `compose.yaml` | Runs migrations: an `alembic upgrade head` step (or documented command) for the app |
| `CLAUDE.md` | Migration commands |

## New concepts

- **SQLAlchemy `Session`:** the Unit of Work. Comparable to Doctrine's `EntityManager` (`persist`/`flush`) rather than Eloquent's Active Record. Models are plain mapped classes, and saving goes through the session.
- **Typed mappings (`Mapped[int]`):** comparable to Doctrine attributes `#[ORM\Column]`.
- **Alembic:** comparable to Doctrine Migrations or `php artisan migrate`. Each revision has `upgrade()` and `downgrade()` functions.
- **Dependency with `yield`:** like a Laravel middleware that opens and closes a resource around each request.
- **Transaction-per-test rollback:** comparable to Laravel's `RefreshDatabase` / `DatabaseTransactions` traits.

## Testing strategy

- **Repository tests:** add a document, get it, look it up by sha256, and check that a duplicate sha256 violates the unique constraint.
- **Migration tests:** run `upgrade head`, then `downgrade base`, then `upgrade head` again on the test database.
- **`/health` tests:**
  - With no `DATABASE_URL` → `not_configured`.
  - With a dependency override that simulates a failure → `unavailable`.
  - With the real test database → `ok`.
- **Required runs:**
  - Locally without Postgres, these tests skip with a reason.
  - `docker compose run --rm test` must run them **with no skips**.
  - CI is configured to run them; a remote green run requires an approved push.

## Acceptance criteria

1. The Python 3.14 wheels for `sqlalchemy`, `psycopg[binary]` and `alembic` install cleanly with `uv`. If one doesn't, escalate; no silent pinning or downgrading.
2. `alembic upgrade head` creates the `documents` table. `downgrade base` and `upgrade head` both round-trip cleanly.
3. The repository and health tests pass against PostgreSQL in `docker compose run --rm test`, with **0 database tests skipped**. Show this with pytest's `-rs` output.
4. Without a database, the app still starts, `/health` reports `"database": "not_configured"` or `"unavailable"`, and the response still contains `"status": "ok"`.
5. CI is configured with a Postgres service and `FINDORA_REQUIRE_DB_TESTS=1`. A remote CI result is reported only after an approved push.
6. The T02 characterization tests still pass.
7. Ruff passes. Review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

Tables for extraction runs, invoices, issues and corrections (T12). File storage (T13).

## Escalation points

- A dependency fails to install on Python 3.14.
- Any destructive operation on a database other than the test database.

## Implementation notes

- **Dependencies (AC1):** `uv add sqlalchemy alembic "psycopg[binary]"` installed cleanly on Python 3.14 with binary wheels: SQLAlchemy 2.1.10, Alembic 1.20.1, psycopg 3.3.10 (the libpq implementation is `binary`). No pins or workarounds were needed.
- **Migrations ship inside the package** (`findora.persistence:migrations`), and the Alembic config is in `pyproject.toml` `[tool.alembic]`. The originally planned root `alembic/` + `alembic.ini` would not be in the runtime Docker image, which copies only `src/`. This deviates from the spec's file table, but the same commands now work locally and in containers.
- **Bug found by the Docker run:** `env.py` initially read the URL with `config.get_main_option()`, which needs an `.ini` section, so the CLI failed with "No config file 'alembic.ini'". The tests hadn't caught it because they create that section programmatically. **Fixed:** the URL is now passed through `config.attributes["database_url"]` (tests), falling back to `Settings.database_url`.
- **Compose:** a one-shot `migrate` service (runtime image, `alembic -c pyproject.toml upgrade head`). `app` waits for it with `service_completed_successfully`.
- **CI:** a `postgres:17` service container (database `findora_test`), with `FINDORA_TEST_DATABASE_URL` and `FINDORA_REQUIRE_DB_TESTS=1`.
- **`/health`:**
  - The new `database` field is additive and `status` keeps its meaning.
  - The handler documentation is a *comment*, not a docstring, because FastAPI publishes docstrings as the OpenAPI description. The snapshot test caught that.
  - **Contract evolution, approved in this spec (AC4):** the characterization test's health assertion was updated from `{"status": "ok"}` to `{"status": "ok", "database": "not_configured"}`. That is the only characterization assertion that changed, and the OpenAPI snapshot is unchanged.
- **Safety:**
  - The test fixtures refuse any database whose name doesn't end with `_test` or start with `test_` (tightened in review round 1), because the migration test runs `downgrade base`.
  - `DATABASE_URL` is a `SecretStr`, since it contains the password.
  - The health check logs only the exception type.
- **Session per test:** an outer transaction plus `join_transaction_mode="create_savepoint"`, so repository flushes and even IntegrityErrors are rolled back.
- **Local run (no Postgres)**, *superseded by the post-review counts below*: 29 passed, 7 skipped, each with the reason "FINDORA_TEST_DATABASE_URL is not set". With `FINDORA_REQUIRE_DB_TESTS=1` they error instead.
- **Docker verification**, *runs 1–3, superseded by runs 4–5 below* (implementer; transcript with file hashes in `/tmp/claude-1000/s/067863607588/scratchpad/t06-docker-verification.log`, run 3):
  - migrate exits 0, and `alembic current` shows `0001 (head)`
  - the `documents` columns are as modelled
  - `/health` → `{"status":"ok","database":"ok"}`
  - test container: all 7 database tests plus the health tests PASSED, 0 skipped; full suite 36 passed
  - `down` without `-v`
- **Remote CI:** configured but not run; that needs an approved push.
- **Review round 1: CHANGES_REQUESTED.** All findings were fixed:
  1. *Important.* An empty or malformed `DATABASE_URL` made `/health` return 500, because engine creation happened outside the error handling.
     - **Fix:** `Settings` now treats empty or whitespace values of `DATABASE_URL`, `GEMINI_API_KEY` and `GEMINI_MODEL` as not configured. `get_database_status` catches engine-creation errors (`SQLAlchemyError`, `ValueError`), logs only the type and returns `unavailable`.
     - **Tests:** an empty URL (`""`, spaces) gives `not_configured`, and a malformed URL (no scheme, a non-numeric port) gives `unavailable`.
     - **Side effect (an improvement):** `GEMINI_API_KEY=` (empty, as in `.env.example`) now gets `503 "AI provider is not configured."` instead of attempting a provider call.
  2. *Minor.* The guard against destructive tests matched any name containing "test" (for example "latest").
     - **Fix:** the database name must now end with `_test` or start with `test_` (`is_test_database_name`).
     - **Tests:** unit tests that need no database.
  3. *Minor.* The "unavailable" health test opened a real TCP connection.
     - **Fix:** it now monkeypatches `create_db_engine` with a `FailingEngine` whose `connect()` raises `OperationalError`. No network is involved, the real status code path runs, and nothing is left in the engine cache.
  4. *Nit.* The T03 health assertion is back to an exact dict.
  5. *Nit.* The `sessionmaker` is now cached per engine.
  6. *Nit.* `env.py` sets up basic logging when no handlers exist, so `migrate` container logs are useful.
  7. *Nit.* The CLAUDE.md wording is corrected: only `DATABASE_URL` goes through `Settings`.
- **After the fixes:**
  - Local: 43 passed, 7 skipped (no Postgres, reasons shown).
  - Docker run 4 (appended to the transcript, with hashes): `/health` `database: ok`; test container: 14 DB and health tests PASSED with 0 skipped, full suite 50 passed; the migrate logs show Alembic output.
- **Review round 2: APPROVE.**
  - *Minor:* URLs for other database backends still produced a 500 (`mysql://` → `ModuleNotFoundError`, `sqlite://` → `TypeError` on `connect_timeout`). **Fixed:** `get_engine` rejects any backend other than `postgresql` with a `ValueError` (ADR-0005), which the health path maps to `unavailable`. `mysql://` and `sqlite://` cases were added to the malformed-URL test.
  - *Minor:* outdated notes. Corrected: the guard rule is updated, and earlier runs and counts are marked superseded.
  - *Nit:* the stray backtick in the docstring was removed.
- **Final verification (run 5, appended to the transcript with hashes):** this is the authoritative evidence for QA.
  - `/health` → `{"status":"ok","database":"ok"}`
  - `alembic current` → `0001 (head)`
  - test container with `FINDORA_REQUIRE_DB_TESTS=1`: 7 of 7 database tests PASSED, 0 skipped; full suite 52 passed
  - local: 45 passed, 7 skipped (no Postgres)

## Completion report
- **Status:** done-pending-push. Everything is verified except the remote GitHub Actions run, which needs push approval.
- **Changed files:**
  - New:
    - `src/findora/persistence/`: `__init__`, `models`, `db`, `repositories`, `migrations/` with `env.py`, `script.py.mako` and `versions/0001_create_documents.py`
    - tests: `tests/db/{__init__,conftest,test_document_repository,test_migrations,test_health_database}.py`, `tests/test_health.py`, `tests/test_test_database_guard.py`
  - Modified:
    - source and config: `pyproject.toml`/`uv.lock` (3 dependencies + `[tool.alembic]`), `src/findora/config.py`, `src/findora/api/health.py`
    - existing tests: `tests/conftest.py`, `tests/test_api_characterization.py` (approved additive health assertion), `tests/test_api_errors.py`, `tests/test_config.py`
    - CI and Docker: `.github/workflows/ci.yml` (Postgres service), `compose.yaml` (`migrate` service)
    - docs: `CLAUDE.md`, `ROADMAP.md`.
- **Key code paths:**
  - `GET /health` → `get_database_status(settings)`: `get_engine` (cached engine, PostgreSQL only) → `check_database` (`SELECT 1`) → ok / unavailable / not_configured. It never raises.
  - `get_session` gives one session per request; `DocumentRepository` flushes and the caller commits.
  - `env.py` takes the URL from `config.attributes["database_url"]` (tests) or from `Settings.database_url`.
- **Decisions:**
  - Migrations live inside the package, with the config in `[tool.alembic]` (the runtime image copies only `src/`).
  - A one-shot `migrate` Compose service.
  - Empty optional settings are treated as not configured.
  - Only PostgreSQL URLs are accepted.
  - Destructive-test guard: the database name must be `*_test` or `test_*`.
  - Per-test rollback through savepoints.
- **Quality gates:**
  - ruff check ✔, ruff format ✔
  - pytest locally: 45 passed, 7 skipped (no Postgres; reason "FINDORA_TEST_DATABASE_URL is not set")
  - Docker test container: 52 passed, 0 skipped
- **Code review:**
  - Round 1, CHANGES_REQUESTED: 1 important, 2 minor, 4 nits. All fixed.
  - Round 2, APPROVE: 2 minor and 1 nit, all fixed afterwards.
- **QA:** OVERALL PASS on AC1–AC7. AC2 and AC3 rest on the implementer's run-5 Docker transcript, which QA checked against the working tree (28 of 28 hashes match). The remote part of AC5 is NOT VERIFIABLE until the push.
- **Open issues / skipped checks:**
  - The remote CI run is pending push approval.
  - The Docker/PostgreSQL evidence was produced by the implementer, because the QA agent cannot reach the Docker socket.
  - The `migrate` service ran against an existing volume that was already at head, so a first-time "Running upgrade" log line was not captured. The migration test does prove upgrade from base, against the test database.

## Remote CI verification (2026-12-09)
- **GitHub Actions run 48328102747** on commit `0818b65` (branch `feature/batch-1-foundation`): **success**.
  - ruff check ✔, ruff format --check ✔
  - `pytest -rs`: **388 passed, 0 skipped**, including all 7 `tests/db` tests, against the `postgres:17` service with `FINDORA_REQUIRE_DB_TESTS=1`.
- **Earlier failed runs:** 48303456574 (`setup-uv@v10` does not exist) and 48303591121 (ruff `EXE001` on the hook scripts). Both were fixed; see the T04 and T06A specs.
