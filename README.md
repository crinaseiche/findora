# Findora

[![CI](https://github.com/crinaseiche/findora/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/crinaseiche/findora/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Findora is being built into an **AI-powered Document Intelligence Platform** that turns unstructured business documents into validated, structured data. The first use case is supplier invoice processing for Nordvale Distribution GmbH, a fictional German distribution company. The planned pipeline is Upload → Read → Extract → Validate → Store → Review. A human reviews and approves or rejects every invoice. The pipeline will be built with LangChain and LangGraph and measured with evaluations on synthetic invoices. See the [product vision](docs/PRODUCT_VISION.md).

It is a production-oriented AI engineering learning project. All data is public or synthetic.

## Status

| | |
|---|---|
| **Done (Batch 2: extraction baseline)** | Synthetic invoice dataset; PDF reading; LLM extraction with Claude Haiku 5.5; an evaluation harness and a first baseline |
| **Done (Batch 1: foundation)** | Package layout and typed settings; characterization tests; CI; Docker Compose with PostgreSQL 17; SQLAlchemy 2.0 + Alembic database layer; a guarded agentic development harness |
| **Next (Stage 1)** | Evaluation data with absent fields, validation rules, a LangGraph workflow and a review UI |
| **Later (not approved)** | Email ingestion, ERP integration, more document types, dashboards and reporting, and a RAG business assistant (Stage 2). These are roadmap only |

**Invoice extraction works as a component, but has no API endpoint yet.** Today the API offers a health check and a legacy free-text extraction endpoint. See [`ROADMAP.md`](ROADMAP.md) for batches and task status.

### Baseline (2026-12-29)

Claude Haiku 5.5 at effort `low`, on 20 clean synthetic invoices ([report](evals/results/20261229T161729Z_claude-haiku-5-5.md)):

| Metric | Result |
|---|---|
| Field accuracy and completeness | 850/850 values |
| LLM latency, p50 / max | 2.8 s / 4.7 s |
| Estimated cost per 1,000 pages | $0.65 |

**This shows that the pipeline works, not that extraction is solved.** All invoices share one layout, and a throwaway regex parser (not in the repository) written for that layout also scores 850/850. No field is missing from these invoices, so hallucination is not measured. See the [analysis](docs/tasks/010-evaluation-harness.md#baseline-analysis-2026-12-29).

## Tech stack

Python 3.14 · [uv](https://docs.astral.sh/uv/) · FastAPI · Pydantic / pydantic-settings · LangChain (Claude, Gemini) · SQLAlchemy 2.0 · Alembic · PostgreSQL 17 · pytest · Ruff · Docker Compose · GitHub Actions

## Quickstart

### Local (uv)

```bash
uv sync                                     # installs dependencies and the findora package
cp .env.example .env                        # then fill in values as needed
uv run uvicorn findora.main:app --reload    # http://127.0.0.1:8000/docs
```

The app starts without any configuration:
- `/health` works.
- The extraction endpoint answers `503` until `GEMINI_API_KEY` is set.

### Docker Compose

```bash
docker compose up -d --build    # PostgreSQL 17 → migrations → API on http://127.0.0.1:8000
curl http://127.0.0.1:8000/health
docker compose down             # keeps data; `down -v` would delete the volumes
```

The app container reads `.env` (or the file named by `FINDORA_ENV_FILE`). For a run without secrets, use `FINDORA_ENV_FILE=.env.example docker compose --env-file .env.example up -d`.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | `{"status": "ok", "database": "ok" \| "unavailable" \| "not_configured"}` |
| `POST` | `/api/v1/extractions` | **Legacy.** `{"text": "..."}` → technologies, locations and summary, via Gemini. It makes a **real, paid LLM call** when a key is configured. |

Interactive docs are at `/docs` when the app is running.

## Configuration

All settings come from environment variables or `.env`. Every application and Compose variable is documented in [`.env.example`](.env.example). `FINDORA_ENV_FILE` (which env file the app container reads) and `FINDORA_ALLOW_PAID_CALLS` (the opt-in for live tests) are set per command.

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY`, `GEMINI_MODEL` | LLM provider for the legacy endpoint (optional) |
| `FINDORA_LLM_PROVIDER`, `FINDORA_LLM_MODEL`, `ANTHROPIC_API_KEY` | Invoice extraction provider, model and key (no default, no fallback; ADR-0002) |
| `FINDORA_LLM_TIMEOUT_S`, `FINDORA_LLM_MAX_RETRIES`, `FINDORA_LLM_MAX_OUTPUT_TOKENS`, `FINDORA_LLM_EFFORT` | Limits on every extraction call (defaults 30 s, 2 retries, 4096 tokens; effort is Anthropic only) |
| `LOG_LEVEL` | Logging level (default `INFO`) |
| `DATABASE_URL` | PostgreSQL connection (optional; `/health` reports `not_configured` without it) |
| `POSTGRES_*`, `*_HOST_PORT` | Docker Compose database and ports |

Never commit `.env`. It is gitignored and excluded from Docker build contexts.

## Development

```bash
uv run ruff check . && uv run ruff format --check .   # lint and format
uv run pytest                                          # default suite: fakes only, no paid LLM calls
uv run alembic -c pyproject.toml upgrade head          # apply migrations (needs DATABASE_URL)
docker compose run --rm test                           # full suite in Docker against PostgreSQL
uv run python -m scripts.invoice_generator             # regenerate the synthetic gold dataset (deterministic)
```

- **Database tests** (`tests/db/`) need `FINDORA_TEST_DATABASE_URL`. The database name must end with `_test` or start with `test_`. Without it they skip with a reason. In CI and in the Docker `test` service they are required.
- **Live tests** (`@pytest.mark.live`) make real, paid LLM calls. They are deselected by default and need explicit opt-in and approval (ADR-0002).
- **Evaluations** compare extractions with the gold dataset and write a report to `evals/results/`:
  - `uv run python -m findora.evals.run --fake` is free and uses no LLM.
  - A real run makes **paid** calls. It needs approval and `FINDORA_ALLOW_PAID_CALLS=1`. The defaults are 5 documents and a cap of $0.50.
- **CI** (`.github/workflows/ci.yml`) runs on every pull request and on pushes to `main`. It has two jobs:
  - lint, format and tests against PostgreSQL
  - a Docker build and smoke test: images, migrations, `/health`, and the containerised suite.

  CI receives no secrets.

## Architecture

The code uses a `src/` layout. The package is `findora`.

- **`api/`:** routers, dependencies and error mapping. It is the HTTP layer only.
- **`config.py`:** typed settings, created lazily.
- **`text_extraction/`:** the legacy LangChain structured-output feature. The model is injected, so tests use fakes.
- **`invoices/`:** the invoice data model, the validation rule catalogue and identifier checks.
- **`reading/`:** PDF to text (pypdf layout mode). Unsupported files are rejected before any LLM call.
- **`llm/`:** builds the configured chat model (provider, model, timeout, retries) from settings.
- **`invoice_extraction/`:** the invoice extractor. It covers the LLM-facing schema, the prompt, the mapper to the domain model, and token, latency and cost metering.
- **`evals/`:** field-level evaluation against the gold dataset, with cost caps and reports.
- **`persistence/`:** SQLAlchemy models, repositories and Alembic migrations. It is the only code that talks SQL.

Design decisions are recorded as ADRs in [`docs/adr/`](docs/adr/README.md):

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-two-stage-scope-invoices-first.md) | Two-stage scope: invoices first |
| [0002](docs/adr/0002-llm-provider-and-cost-policy.md) | LLM providers and cost policy |
| [0003](docs/adr/0003-controlled-agentic-development.md) | Controlled agentic development |
| [0004](docs/adr/0004-src-package-layout.md) | `src/` package layout |
| [0005](docs/adr/0005-postgresql.md) | PostgreSQL with Docker Compose |
| [0006](docs/adr/0006-pdf-reader.md) | pypdf (layout mode) as the PDF reader |

## How this project is developed

Work is planned in batches of numbered tasks:
- [`ROADMAP.md`](ROADMAP.md) lists the batches and their status.
- [`docs/tasks/`](docs/tasks/) holds a spec with acceptance criteria for each task.

Development uses Claude Code as a *controlled* agent (see [ADR-0003](docs/adr/0003-controlled-agentic-development.md) and [`CLAUDE.md`](CLAUDE.md)):
- Every task gets an independent, read-only code review and a QA check against its acceptance criteria.
- Guard hooks ask before known paid-call triggers (and deny them for review agents), deny common secret-exposure commands, and deny repository writes by the review agents. They are a backstop, not a guarantee. They have regression tests in `tests/hooks/`.
- **Changes reach `main` only through pull requests with green CI.** The owner reviews and merges them.

## License

[MIT](LICENSE)
