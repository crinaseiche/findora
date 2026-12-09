# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Findora is a FastAPI service that is growing into an invoice extraction platform (see `ROADMAP.md`). Today it exposes a legacy endpoint that extracts structured information (technologies, locations, summary) from free text using Gemini via LangChain. Python >=3.14, managed with `uv`.

## Commands

- Install deps (also installs the `findora` package in editable mode): `uv sync`
- Run the API (dev): `uv run uvicorn findora.main:app --reload`
- Lint/format: `uv run ruff check .` / `uv run ruff format .`
- Tests: `uv run pytest` (single test: `uv run pytest path/to/test.py::test_name`).
  - The default run deselects `live` tests, which make real, paid LLM calls.
  - Tests replace dependencies through `app.dependency_overrides`, using fake services or fake LangChain runnables.
  - `tests/test_api_characterization.py` pins the public API contract, including an OpenAPI snapshot in `tests/snapshots/openapi.json`. Its assertions must not be edited to make a refactoring pass.
- List the models available to your API key: `uv run python scripts/list_gemini_models.py`
- **CI** (`.github/workflows/ci.yml`) runs on every push and PR, using Python 3.14 and `uv sync --frozen`.
  - Steps: `ruff check`, `ruff format --check`, `pytest -rs`.
  - The workflow gets no secrets, and `FINDORA_ALLOW_PAID_CALLS=0` is set.
  - To reproduce it locally, run the same commands.

- **Database migrations (Alembic):** configured in `pyproject.toml` (`[tool.alembic]`); the migrations live in `src/findora/persistence/migrations/`.
  - Apply: `uv run alembic -c pyproject.toml upgrade head` (needs `DATABASE_URL`).
  - Create a new one: `uv run alembic -c pyproject.toml revision -m "..."`. Write or review migrations by hand; autogenerate output is only a draft.
  - In Docker, the one-shot `migrate` service runs `upgrade head` before `app` starts.
- **Database tests:** they live in `tests/db/` and need `FINDORA_TEST_DATABASE_URL`. The database name must end with `_test` or start with `test_`.
  - When the URL is missing, they skip with a reason.
  - With `FINDORA_REQUIRE_DB_TESTS=1` (CI, the Docker `test` service), they fail instead of skipping.
  - Each test runs inside a transaction that is rolled back.
- **Docker** (see ADR-0005):
  - `docker compose up -d` starts PostgreSQL 17 and the API (`http://127.0.0.1:8000`).
  - `docker compose run --rm test` runs the full test suite in the `dev` image against PostgreSQL. It never receives `.env`.
  - `docker compose down` stops the stack. **Never** run `down -v` without approval, because it deletes data.
  - The app container reads `${FINDORA_ENV_FILE:-.env}`. Verification runs by agents use `FINDORA_ENV_FILE=.env.example` and `--env-file .env.example`, so Compose never reads real secrets.
  - `docker compose config` prints resolved environment values, including the contents of the app's env file. Only ever run it as `FINDORA_ENV_FILE=.env.example docker compose --env-file .env.example config --quiet`. **Both** settings are required, and `--quiet` should be used whenever possible.

## Configuration

Copy `.env.example` to `.env`.

- **How settings are read:** `findora.config.Settings` (pydantic-settings) reads environment variables and `.env`. Settings are created lazily through `get_settings()`, never at import time.
- **Variables:** `GEMINI_API_KEY` (a `SecretStr`), `GEMINI_MODEL`, `LOG_LEVEL` and `DATABASE_URL` (a `SecretStr`, optional).
- **Compose and database variables:** `POSTGRES_*`, `POSTGRES_HOST_PORT`, `APP_HOST_PORT`, `DATABASE_URL` and `FINDORA_TEST_DATABASE_URL`/`FINDORA_REQUIRE_DB_TESTS` are documented in `.env.example`. Compose uses them. Of these, only `DATABASE_URL` goes through `Settings`. The test variables are read by `tests/db/conftest.py`. `Settings` ignores unknown variables and treats empty optional values (for example `DATABASE_URL=`) as not configured.
- **Without them:** the app starts, and `POST /api/v1/extractions` answers `503 "AI provider is not configured."`.

## Architecture

`src/` layout. The package is `findora` (see ADR-0004).

- **`findora/main.py`:** `create_app()` registers the routers and error handlers. The lifespan hook configures logging. `app` is the uvicorn target.
- **`findora/config.py`:** `Settings` and `get_settings()`.
- **`findora/api/`:** the HTTP layer.
  - `health.py`: `GET /health`.
  - `extractions.py`: `POST /api/v1/extractions`, plus the `get_extraction_service()` dependency, which builds the Gemini-backed service once per configuration.
  - `error_handlers.py`: maps domain errors to HTTP:
    - `ProviderUnavailableError` → 503
    - `ProviderNotConfiguredError` → 503
    - `InvalidProviderResponseError` → 502
- **`findora/text_extraction/`:** the legacy free-text feature.
  - `service.py`: `ExtractionService` receives a structured-output runnable through its constructor, so a fake can be injected in tests. `build_gemini_extraction_service()` wraps `ChatGoogleGenerativeAI(timeout=30, max_retries=0).with_structured_output(ExtractionResponse)`. The service translates `GoogleAPIError` into domain errors.
  - `schemas.py`: the request and response models. The `Field(description=...)` text on `ExtractionResponse` is part of the prompt, so changing a description changes extraction behaviour.
  - `errors.py`: the domain errors.
- **`findora/persistence/`:** the only code that talks SQL.
  - `models.py`: SQLAlchemy 2.0 typed models (`Document`), with constraint naming conventions.
  - `db.py`: a cached engine per URL, plus these FastAPI dependencies:
    - `get_engine`
    - `get_session` (one session per request)
    - `get_database_status`
  - `repositories.py`: `DocumentRepository`. It flushes; committing is the caller's decision.
  - `migrations/`: Alembic.
- **`GET /health`** returns `{"status": "ok", "database": "ok" | "unavailable" | "not_configured"}`. The `database` field is additive (T06), and the OpenAPI document is unchanged.
- **`findora/logging_config.py`:** logging setup for the `findora` logger. Never log request text or secrets.

## Project Goals

Findora is a production-oriented AI engineering learning project
focused on document intelligence, structured extraction, RAG,
agentic workflows, MCP, and AI evaluation.

Use public or synthetic data only.

## Engineering Principles

- Prefer simple, maintainable solutions over unnecessary abstractions.
- Follow separation of concerns and single responsibility.
- Use explicit type hints and meaningful names.
- Prefer deterministic processing over LLM calls when possible.
- Use stable dependencies managed exclusively through uv.
- Avoid introducing dependencies without explaining their purpose.
- Never expose secrets or API keys.
- Do not introduce paid services without explicit approval.

## Development Workflow

- Work on one clearly defined task at a time.
- Analyze the existing implementation before proposing changes.
- Explain architectural decisions and trade-offs.
- Obtain approval before implementing architectural changes.
- Do not modify unrelated files or functionality.
- Do not silently change existing API contracts.
- Add tests for new functionality and bug fixes.
- Run relevant tests and Ruff checks after implementation.
- Report failed checks and unresolved issues honestly.
- Never commit or push changes without explicit approval.
- Keep documentation consistent with the implementation.

## Project Workflow

- **Scope:** Stage 1 (invoice extraction) is the only active scope. Stage 2 (the conversational assistant) must not be implemented until it is approved. See `ROADMAP.md` and `docs/adr/0001-*`.
- **Planning artefacts:**
  - `ROADMAP.md`: batches, tasks and their status
  - `docs/tasks/NNN-*.md`: numbered task specs with acceptance criteria
  - `docs/adr/`: architecture decisions.
- **Executing tasks:** use the `execute-task` skill (`.claude/skills/execute-task/SKILL.md`). Each task gets:
  - implementation and tests
  - quality gates
  - an independent review by the `code-reviewer` subagent
  - acceptance verification by the `qa-verifier` subagent
  - a completion report in its spec.
- **Batch autonomy:** once the owner approves a batch, its tasks run sequentially without approval per step.
- **Bounded loops:** at most 3 correction attempts per issue, then stop and report the blocker.
- **Done means done:** never mark a task `done` unless QA passes every acceptance criterion. Never weaken criteria, tests or lint rules to get a pass.
- **Git:**
  - Work on the batch branch.
  - Commit locally only when authorised for the batch, one commit per verified task, with the task ID in the message.
  - Stage files explicitly by path.
  - Never push, merge, force-push, rewrite history or delete branches without approval.

## Autonomy and Escalation

Stop and ask the owner before:
- Architectural changes beyond the approved plan or ADRs, or any change to the functional scope.
- Destructive operations: deleting data or volumes, `git reset`/`clean`, dropping non-test databases.
- Accessing or exposing secrets. Never read `.env`.
- **Any real, paid LLM API call.**
- Unexpected dependency or compatibility decisions.
- Changes that weaken security or quality gates.
- Git operations not authorised for the current batch.

## LLM Cost Policy (ADR-0002)

- The default test suite never calls external LLM APIs. Use fake models and dependency overrides.
- Real-API tests are marked `@pytest.mark.live` and run only with `-m live` **and** `FINDORA_ALLOW_PAID_CALLS=1`, after owner approval.
- **Where paid calls are never allowed:** CI, the review agent and the QA agent never make paid calls or run evaluations.
- A `PreToolUse` hook asks for confirmation on Bash commands that match known paid-call triggers: `FINDORA_ALLOW_PAID_CALLS`, pytest `-m … live`, `evals.run`. It is a backstop, not a guarantee. Never send requests to LLM-backed endpoints of a locally running app that may hold real keys.
- Provider and model are configured through environment variables. Never silently switch to another (or more expensive) model.
- Evaluation defaults: 5 documents, an estimated cost cap of $0.50 per run.
- Track tokens, model, latency and estimated cost per extraction.

## Learning Requirements

The project owner is an experienced PHP backend developer
transitioning into Python and AI engineering.

- Explain unfamiliar Python and AI engineering concepts.
- Use PHP or Laravel comparisons when helpful.
- Explain why a solution was chosen, not only what it does.
- After implementation, summarize the changed files,
  important code paths, and architectural decisions.
- Do not hide complexity behind unexplained abstractions.
- Prioritize understanding and engineering quality over speed.

