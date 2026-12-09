# T02: Characterization tests for existing behaviour

- **Status:** done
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
| `extraction_service.py` | `load_dotenv()` moved from import time into `ExtractionService.__init__` (needed for AC2, option a) |
| `CLAUDE.md`, `ROADMAP.md`, `tests/snapshots/openapi.json` | Docs, status, contract snapshot |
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

## Implementation notes

- **Baseline:** before any code change, the OpenAPI document was captured from the HEAD code (with dummy, non-secret env values) into `tests/snapshots/openapi.json`. `test_openapi_contract_is_unchanged` compares the full document, which proves AC4.
- **Smallest change in `main.py`:** `get_extraction_service()` is `@lru_cache(maxsize=1)` and injected with `Annotated[ExtractionService, Depends(...)]`. Endpoint signatures and responses are unchanged.
- **AC2, option (a):** `load_dotenv()` moved from module import into `ExtractionService.__init__`, so nothing loads `.env` at import time. `test_app_imports_without_llm_configuration` additionally imports the app in a fresh interpreter, from an empty temporary directory (no `.env` to find) and with the Gemini variables removed. The whole suite is also run with `env -u GEMINI_API_KEY -u GEMINI_MODEL`.
- **Constructing `GoogleAPIError`:** it is `google.genai.errors.ServerError` underneath, so the test builds it with `(code, response_json)`.
- **`httpx`** is already installed as a transitive dependency (0.28.1), so it wasn't declared.
- **Pytest config:** `pythonpath = ["."]` is needed for the flat layout and will be removed in T03 once the package is installed. `live` is registered and deselected through `addopts`.
- **Hand-off to T03 (review finding 2):** with lazy creation, a missing `GEMINI_API_KEY` or `GEMINI_MODEL` now surfaces as an unhandled `KeyError` (500) on the first extraction request, instead of an import-time crash. `lru_cache` does not cache exceptions, so each request retries. T03 already specifies mapping a missing configuration to `503 "AI provider is not configured."`.

## Completion report

- **Status:** done
- **Changed files:**
  - `main.py`, `extraction_service.py`, `pyproject.toml` (pytest config)
  - `tests/__init__.py`, `tests/conftest.py`, `tests/test_api_characterization.py`, `tests/snapshots/openapi.json`
  - `CLAUDE.md`, `ROADMAP.md`, this spec
- **Key code paths:**
  - `main.get_extraction_service()` uses `lru_cache` + `Depends`.
  - `tests/conftest.client` uses `dependency_overrides` with `FakeExtractionService`.
  - `test_openapi_contract_is_unchanged` compares the full OpenAPI document against the snapshot.
  - `test_app_imports_without_llm_configuration` imports the app in a subprocess, from an empty directory, with no keys.
- **Decisions:** AC2 uses option (a): no `.env` loading at import time. The OpenAPI snapshot is the contract oracle for later refactors.
- **Quality gates:**
  - ruff check ✔
  - ruff format ✔
  - pytest: 7 passed, 0 skipped (run with `GEMINI_API_KEY` and `GEMINI_MODEL` unset)
- **Code review:** APPROVE, 2 minor findings.
  - The file table was completed.
  - The missing-config 500 was handed off to T03, as already specified there.
- **QA:** OVERALL PASS, AC1–AC7 PASS. QA independently regenerated the OpenAPI document from HEAD and confirmed it matches the snapshot.
- **Open issues / skipped checks:**
  - The 503 response is not documented in OpenAPI. It wasn't at HEAD either, so this is not a contract change.
  - **Process deviation:** while checking AC5, the QA agent ran `uv run pytest -m live`. It selected 0 tests, so no call was made and nothing was spent, but this breaks the QA prompt's rules. It was reported to the owner.
- **Commit:** see `git log` (subject `T02: ...`).
