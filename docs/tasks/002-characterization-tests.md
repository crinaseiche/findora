# T02: Characterization tests for existing behaviour

- **Status:** planned
- **Batch:** 1
- **Related ADRs:** [0001](../adr/0001-two-stage-scope-invoices-first.md)

## Problem

Findora has no tests. T03 will move every module and change how configuration is loaded, and without tests a broken API contract would go unnoticed. The code also can't be tested as it stands:
- `main.py` creates `ExtractionService()` when the module is imported.
- `ExtractionService.__init__` reads `os.environ["GEMINI_API_KEY"]`.
- So simply importing the app fails when no key is set, and the service can't be swapped for a fake.

## Approach and why

Write **characterization tests**: tests that pin down today's observable behaviour before refactoring, which is a standard legacy-code technique. They need the smallest possible change to make the code testable:
- Replace the module-level `service = ExtractionService()` with a dependency function, `get_extraction_service()`, that creates the service lazily and caches it (`functools.lru_cache`).
- The endpoint receives the service through `Depends(get_extraction_service)`.
- Tests replace it via `app.dependency_overrides`, with a fake that needs no API key and makes no network call.

**Behaviour pinned:**
- `GET /health` returns `200 {"status": "ok"}`.
- `POST /api/v1/extractions` with valid text returns `200` and exactly the keys `technologies`, `locations`, `summary`, with the right types.
- `POST /api/v1/extractions` with `{"text": ""}` or with no `text` returns `422`.
- When the provider raises `GoogleAPIError`, the endpoint returns `503 {"detail": "AI provider is temporarily unavailable."}`.
- The app module can be imported without `GEMINI_API_KEY` or `GEMINI_MODEL` set.

## Files and components affected

| File | Change |
|---|---|
| `main.py` | Lazy, cached dependency `get_extraction_service()`; endpoint uses `Depends` |
| `tests/__init__.py`, `tests/conftest.py`, `tests/test_api_characterization.py` | New |
| `pyproject.toml` | `[tool.pytest.ini_options]`: `testpaths`, a `live` marker registered and deselected by default (`-m "not live"`), and `pythonpath` if it's needed for the flat layout |

`httpx` (needed by FastAPI's `TestClient`) is already installed as a transitive dependency. If it has to be declared, it is added to the **dev** group only; that is pre-approved.

## New concepts

- **Characterization tests:** tests that pin current behaviour before a refactor. Same idea as the PHPUnit "golden master" tests written before refactoring a legacy Symfony controller.
- **FastAPI `Depends` and `dependency_overrides`:** FastAPI's dependency injection. `dependency_overrides[get_service] = lambda: fake` is like `$this->app->instance(Service::class, $mock)` in a Laravel test.
- **pytest fixtures:** functions that provide test setup, injected by parameter name. They're like PHPUnit's `setUp()`, but you compose them per test.
- **`functools.lru_cache`:** memoisation. Used here as a lazy singleton, similar to a Laravel `singleton` binding.

## Testing strategy

All tests are deterministic and offline. A fake service returns a fixed `ExtractionResponse` or raises `GoogleAPIError`. Run with `uv run pytest`.

## Acceptance criteria

1. Every behaviour listed above has a test, and the tests pass.
2. The tests pass with `GEMINI_API_KEY` and `GEMINI_MODEL` **unset**. `extraction_service.py` calls `load_dotenv()` when it is imported, which would refill those variables from a local `.env`, so the check must account for it. Either:
   - (a) make sure nothing loads `.env` at import time, or
   - (b) run pytest from a copy of the repo that has no `.env` and with both variables removed from the environment.
   Record which one was used.
3. The tests make no network calls and no real LLM calls.
4. The external API contract is unchanged: same paths, methods, request/response schemas and status codes. The OpenAPI paths and schemas match before and after.
5. The `live` marker is registered and deselected by default.
6. `ruff check` and `ruff format --check` pass.
7. Independent review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

Moving files (T03), new settings, logging changes, new error mappings.

## Escalation points

Any change that would alter the API contract.
