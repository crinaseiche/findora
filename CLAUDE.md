# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Findora is a FastAPI service that is growing into an invoice extraction platform (see `ROADMAP.md`). Today it exposes a legacy endpoint that extracts structured information (technologies, locations, summary) from free text using Gemini via LangChain. Python >=3.14, managed with `uv`.

## Project Goals and Scope

Findora is a production-oriented AI engineering learning project, focused on document intelligence, structured extraction, agentic workflows and AI evaluation. `docs/PRODUCT_VISION.md` defines the product vision and the V1 requirements (R1–R15).

- **Current scope (Stage 1, active):** intelligent invoice extraction. The pipeline is Upload → Read → Extract → Validate → Store → Review, plus evaluation, built with LangChain and LangGraph.
  - Invoices v1 are single-page, English, EUR and digitally generated (synthetic). The customer is the fictional Nordvale Distribution GmbH (Germany, 19% VAT).
  - Every invoice needs human review. `error` issues block approval, a `warning` can be overridden with a reason, and a rejection needs a reason.
- **Future capabilities (not approved):** email ingestion, ERP integration, other document types, dashboards and reporting, and Stage 2 (RAG over business documents, a vector store, an MCP server, the conversational business assistant). These are roadmap only. Do not implement them, or add their dependencies, without explicit approval (ADR-0001).

## Commands

- Install deps (also installs the `findora` package in editable mode): `uv sync`
- Run the API (dev): `uv run uvicorn findora.main:app --reload`
- Lint/format: `uv run ruff check .` / `uv run ruff format .`
- Tests: `uv run pytest` (single test: `uv run pytest path/to/test.py::test_name`).
  - The default run deselects `live` tests, which make real, paid LLM calls.
  - Tests replace dependencies through `app.dependency_overrides`, using fake services or fake LangChain runnables.
  - `tests/test_api_characterization.py` pins the public API contract, including an OpenAPI snapshot in `tests/snapshots/openapi.json`. Its assertions must not be edited to make a refactoring pass.
  - `tests/hooks/` covers the Claude Code guard hooks.
- List the models available to your API key: `uv run python scripts/list_gemini_models.py`
- **Gold dataset (T07):** `uv run python -m scripts.invoice_generator --seed 7 --out datasets/invoices/v1` regenerates `datasets/invoices/v1/`.
  - The output is byte-deterministic, and a test checks that the committed copy matches it.
  - Changing the generator, the layout or `findora.invoices` changes the dataset. Regenerate and commit both together.
  - The generator uses dev-only dependencies (Faker, ReportLab). The dev Docker image includes `scripts/` and `datasets/`; the runtime image does not.
- **Evaluation (T10):** `uv run python -m findora.evals.run [--split smoke|clean|seeded] [--max-docs N] [--max-calls N] [--max-cost USD] [--fake]` writes JSON and Markdown reports to `evals/results/`.
  - `--fake` is free. A real run is paid: it needs owner approval and `FINDORA_ALLOW_PAID_CALLS=1`.
- **CI** (`.github/workflows/ci.yml`) runs on pull requests, on pushes to `main` and on manual dispatch. A branch push without an open PR is not built. It has two jobs, which are also the required checks:
  - `Lint, format and tests`: Python 3.14, `uv sync --frozen`, `ruff check`, `ruff format --check` and `pytest -rs` against a PostgreSQL 17 service.
  - `Docker build and smoke test`: builds the images, runs `compose up` (db, migrate, app), checks `/health` reports the database as `ok`, and runs the suite in the dev image.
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
  - `docker compose up -d` starts PostgreSQL 17, runs migrations and starts the API (`http://127.0.0.1:8000`).
  - `docker compose run --rm test` runs the full test suite in the `dev` image against PostgreSQL. It never receives `.env`.
  - `docker compose down` stops the stack. **Never** run `down -v` without approval, because it deletes data.
  - The app container reads `${FINDORA_ENV_FILE:-.env}`. Verification runs by agents use `FINDORA_ENV_FILE=.env.example` and `--env-file .env.example`, so Compose never reads real secrets.
  - Use a separate project (`-p <name>`) and separate host ports for isolated verification.
  - `docker compose config` prints resolved secrets. Only run it as `FINDORA_ENV_FILE=.env.example docker compose --env-file .env.example config --quiet`. A hook denies other forms.

## Configuration

Copy `.env.example` to `.env`.

- **How settings are read:** `findora.config.Settings` (pydantic-settings) reads environment variables and `.env`. Settings are created lazily through `get_settings()`, never at import time.
- **Variables:** `GEMINI_API_KEY` (a `SecretStr`), `GEMINI_MODEL`, `LOG_LEVEL` and `DATABASE_URL` (a `SecretStr`, optional).
- **Invoice extraction variables (T09):**
  - `FINDORA_LLM_PROVIDER` (`anthropic` or `google_genai`) and `FINDORA_LLM_MODEL`. There is no default and no fallback.
  - `ANTHROPIC_API_KEY` (a `SecretStr`). Gemini reuses `GEMINI_API_KEY`.
  - `FINDORA_LLM_TIMEOUT_S` (30), `FINDORA_LLM_MAX_RETRIES` (2), `FINDORA_LLM_MAX_OUTPUT_TOKENS` (4096).
  - `FINDORA_LLM_EFFORT` (Anthropic only; the owner chose `low`).
  - The approved model is `claude-haiku-5-5` (ADR-0002).
- **Compose and test variables:** `POSTGRES_*`, `*_HOST_PORT`, `FINDORA_TEST_DATABASE_URL` and `FINDORA_REQUIRE_DB_TESTS` are documented in `.env.example`.
  - Only `DATABASE_URL` goes through `Settings`; the test variables are read by `tests/db/conftest.py`.
  - `Settings` ignores unknown variables and treats empty optional values as not configured.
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
- **`findora/invoices/`:** the invoice domain, with no I/O and no LLM.
  - `models.py`: `Invoice`, `Party`, `BankDetails` and `LineItem` (R3). Amounts are `Decimal`, and every field is optional.
  - `rules.py`: rule IDs, severities, required fields, the expected VAT rate and the ±0.01 tolerance. The rules themselves come in T11.
  - `identifiers.py`: IBAN mod-97 and German VAT ID check digits.
  - `company.py`: `NORDVALE`, the fictional customer.
- **`findora/reading/`:** the Read step (ADR-0006).
  - `read_pdf(bytes) -> ReadDocument`: the text, page count, reader name and version, and elapsed time.
  - It uses pypdf in layout mode, with the alignment spaces squeezed to two-space column gaps.
  - It raises `NotAPdfError`, `EncryptedPdfError`, `TooManyPagesError` (more than 1 page) or `NoTextLayerError` before any LLM call.
  - `scripts/compare_pdf_readers.py` re-runs the comparison; pdfplumber is dev-only.
- **`findora/llm/factory.py`:** `build_chat_model(settings)` uses `init_chat_model`, with the explicit key, timeout, retries, output-token cap and effort. A missing provider, model or key raises `ProviderNotConfiguredError`.
- **`findora/invoice_extraction/`:** the Extract step (T09). It has no endpoint until T13.
  - `schema.py`: `ExtractedInvoice`, the LLM-facing schema, in which every field is a required string (`""` = not on the document). Its descriptions are part of the prompt.
  - `prompts.py`: `PROMPT_VERSION`. Bump it when the prompt or a schema description changes.
  - `mapper.py`: converts the schema to the domain `Invoice`. It reports `missing_fields` and `invalid_values` (kept verbatim) separately and never guesses.
  - `service.py`: `InvoiceExtractor` and `build_invoice_extractor(settings)`, which uses native structured output (`method="json_schema"`, `include_raw=True`).
    - It returns `InvoiceExtraction` (the invoice, missing and invalid fields, raw output and `Metering`).
    - Unusable output (a refusal, `max_tokens`, a parse failure) raises `UnusableExtractionError`, which carries the metering.
  - `pricing.py`: the dated price table, with its sources. An unknown model gets no estimate.
- **`findora/evals/`:** the evaluation harness (T10).
  - `dataset.py` loads a split and checks hashes; `metrics.py` scores each field; `budget.py` holds the caps and the pre-flight estimate; `runner.py` is the loop; `report.py` writes the reports; `run.py` is the CLI.
- **`datasets/invoices/v1/`:** 20 clean and 12 error-seeded invoices (PDF and gold JSON), plus `manifest.json` with hashes and the `smoke`, `clean` and `seeded` splits.
- **`findora/logging_config.py`:** logging setup for the `findora` logger. Never log request text or secrets.

## Engineering Principles

- Prefer simple, maintainable solutions over unnecessary abstractions.
- Follow separation of concerns and single responsibility.
- Use explicit type hints and meaningful names.
- Prefer deterministic processing over LLM calls when possible.
- Use stable dependencies managed exclusively through uv. Explain the purpose of every new dependency.
- Use public or synthetic data only.

## Development Workflow

- Analyse the existing implementation before changing it. Explain decisions and trade-offs.
- Do not modify unrelated files or functionality.
- Never silently change an existing API contract.
- Add tests for new functionality and bug fixes. Run ruff and pytest before reporting.
- Report failed checks and unresolved issues honestly.
- Keep documentation consistent with the implementation.

## Project Workflow

- **Scope:** Only Stage 1 (invoice extraction) is active. Stage 2 requires explicit approval. See `ROADMAP.md` and `docs/adr/0001-*`.
- **Project context:**
  - `docs/PRODUCT_VISION.md` — product vision and requirements.
  - `ROADMAP.md` — batches, tasks and status.
  - `docs/tasks/NNN-*.md` — task specifications and acceptance criteria.
  - `docs/adr/` — architectural decisions.
- **Task execution:** Follow the `execute-task` skill for implementation, testing, independent code review, QA verification and completion reporting.
- **Batch autonomy:** Execute approved batches sequentially without intermediate approval. Stop at the approved batch boundary.
- **Bounded loops:** Maximum 3 correction attempts per issue. Escalate unresolved blockers.
- **Quality:** Mark tasks as done only when all acceptance criteria pass. Never weaken tests, criteria or quality gates to achieve a pass.

### Git

- Work on the approved batch branch.
- When authorized, create one local commit per verified task, including its task ID.
- Stage files explicitly by path.
- Changes reach `main` only through a pull request (template in `.github/`) with both CI jobs green. The owner reviews and merges; Claude never merges.
- Never push, merge, force-push, rewrite history or delete branches without explicit approval.

## Autonomy and Escalation

Stop and ask the owner before:
- Architectural changes beyond the approved plan or ADRs, or any change to the functional scope.
- Destructive operations: deleting data or volumes, `git reset`/`clean`, dropping non-test databases.
- Accessing or exposing secrets. Never read `.env`; never print or log secrets.
- **Any real, paid LLM API call**, or introducing any paid service.
- Unexpected dependency or compatibility decisions.
- Changes that weaken security, cost or quality gates. This includes hooks, agent definitions and permission settings.
- Git operations beyond the Git rules above.

## LLM Cost Policy (ADR-0002)

- The default test suite never calls external LLM APIs. Use fake models and dependency overrides.
- Real-API tests are marked `@pytest.mark.live` and run only with `-m live` **and** `FINDORA_ALLOW_PAID_CALLS=1`, after owner approval.
- CI, the review agent and the QA agent never make paid calls or run evaluations.
- Never send requests to LLM-backed endpoints (for example `POST /api/v1/extractions`) of a locally running app that may hold real keys.
- Provider and model are configured through environment variables. Never silently switch to another (or more expensive) model.
- Evaluation defaults: 5 documents, an estimated cost cap of $0.50 per run.
- Track tokens, model, latency and estimated cost per extraction.

## Guardrails (ADR-0003)

`.claude/hooks/` enforces part of the rules above. This behaviour was verified at runtime in T06A:
- **Paid-call triggers** are **denied** in subagents and need human confirmation (**ask**) in the main session. The triggers are a pytest `-m` selecting `live`, enabling `FINDORA_ALLOW_PAID_CALLS`, `evals.run`, and requests to `/api/v1/extractions`.
- **Secret exposure is denied:** commands referencing a real `.env*` file, and unsafe `docker compose config`. Container environment dumps are asked about in the main session and denied in subagents.
- **The `code-reviewer` and `qa-verifier` agents are read-only:**
  - They have no Edit or Write tools.
  - An agent-scoped hook denies Bash commands that modify the repository.
  - The `execute-task` skill compares a work-tree fingerprint before and after each delegation.
- **Hooks reload mid-session.** `/hooks` lists them.
- **The hooks match command text,** so they are a backstop, not a guarantee. The limits are listed in ADR-0003. Never work around a denial; report it instead.
