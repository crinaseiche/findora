# T06: Database layer (SQLAlchemy 2.0 and Alembic)

- **Status:** planned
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
