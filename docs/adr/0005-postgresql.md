# ADR-0005: PostgreSQL as the relational database, run with Docker Compose

- **Status:** Accepted
- **Date:** 2026-12-09
- **Task:** T05 (environment). T06 adds the database layer.

## Context

Stage 1 persists:
- documents
- immutable extraction runs (including the raw LLM output)
- normalised invoices and line items
- validation issues
- human corrections, with an audit trail.

Later tasks add LangGraph checkpointing (T19). Stage 2 may add vector search. The environment has to be reproducible for development, tests and demos.

## Decision

- **PostgreSQL 17**, running in Docker Compose (`compose.yaml`, service `db`).
- **Separate databases:** `findora` for development and `findora_test` for automated tests. The test database is created by `docker/postgres/init/01-create-test-database.sql` when the volume is first initialised.
- **Python access** goes through SQLAlchemy 2.0, the `psycopg` 3 driver and Alembic migrations (T06).
- **Development-only defaults:** the credentials default to development-only values (`findora` / `findora_dev_only`), which can be overridden in `.env`. Ports are published only on `127.0.0.1`.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| SQLite | No setup; a single file | Single writer; no real JSONB; a separate vector store would be needed in Stage 2; weaker production signal |
| MySQL/MariaDB | Familiar from PHP work | Weaker JSON support; no pgvector; less support in LangGraph checkpointers |
| **PostgreSQL** | JSONB for raw LLM output, strong concurrency, `langgraph-checkpoint-postgres`, `pgvector` available later in the same database | Needs a container: more moving parts than SQLite |

## Consequences

- Docker is part of the development workflow from Batch 1:
  - `docker compose up -d` starts the stack.
  - `docker compose run --rm test` runs the tests against PostgreSQL.
- **CI** runs PostgreSQL as a service container (T06).
- **Running tests on the host:** database tests need `FINDORA_TEST_DATABASE_URL`. Without it they skip with a reason, unless `FINDORA_REQUIRE_DB_TESTS=1` is set, in which case they fail. The variable is set in CI and in the Docker `test` service.
- **No re-initialisation:** the `docker-entrypoint-initdb.d` script runs only for a fresh volume. Changing it requires recreating the `pgdata` volume, which is a destructive operation and needs the owner's approval.
