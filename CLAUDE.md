# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Findora is a small FastAPI service that extracts structured information (technologies, locations, summary) from free text using Gemini via LangChain. Python >=3.14, managed with `uv`.

## Commands

- Install deps: `uv sync`
- Run the API (dev): `uv run uvicorn main:app --reload`
- Lint/format: `uv run ruff check .` / `uv run ruff format .`
- Tests: `uv run pytest` (single test: `uv run pytest path/to/test.py::test_name`). The default run deselects `live` tests (real paid LLM calls). Tests use a fake extraction service via `app.dependency_overrides`; `tests/test_api_characterization.py` pins the public API contract (including an OpenAPI snapshot in `tests/snapshots/openapi.json`) and must not be edited to make a refactoring pass.
- List models available to your API key: `uv run python list_gemini_models.py`

## Configuration

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` and `GEMINI_MODEL`. Both are read with `os.environ[...]` in `ExtractionService.__init__` (which also calls `load_dotenv()`). The service is created lazily by the `get_extraction_service()` dependency on the first extraction request, so the app imports and `/health` works without them.

## Architecture

Flat module layout, three layers:

- `main.py` — FastAPI app. `ExtractionService` is created lazily and cached by the `get_extraction_service()` FastAPI dependency. Endpoints: `GET /health` and `POST /api/v1/extractions`. `GoogleAPIError` from the provider is mapped to HTTP 503.
- `extraction_service.py` — wraps `ChatGoogleGenerativeAI` with `.with_structured_output(ExtractionResponse)`, so the LLM returns a validated Pydantic object directly. The client is configured with `timeout=30` and `max_retries=0` (no automatic retries).
- `schemas.py` — Pydantic models for the request and response. The `Field(description=...)` text on `ExtractionResponse` is part of the prompt sent to the model through structured output, so changing descriptions changes extraction behavior.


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

