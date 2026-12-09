# T03: `src/findora/` package layout, settings and logging

- **Status:** done
- **Batch:** 1
- **Related ADRs:** ADR-0004 (package layout, created in this task)

## Problem

- **Flat layout:** `main.py`, `extraction_service.py` and `schemas.py` sit in the repo root. The planned components (storage, reading, extraction, validation, workflow, persistence) have nowhere to go.
- **Configuration:** values are read ad hoc from `os.environ`, with no types and no single source of truth.
- **Logging:** the code uses `print()` instead of `logging`.
- **Provider errors leak through the layers:** the API layer imports `GoogleAPIError` directly.
- **An empty structured output crashes:** when the LLM returns nothing usable, `with_structured_output` returns `None`. FastAPI then fails while validating the response and returns an unhandled 500.

## Approach and why

**`src/` layout**, installed as a package by uv:
- Code is importable only as `findora.*`, so tests run against the installed package and not against whatever happens to be in the current directory.
- This is the layout the Python Packaging Authority recommends.

**Target structure:**
```
src/findora/
  __init__.py
  main.py                      # create_app(), app instance, logging setup
  config.py                    # Settings (pydantic-settings), get_settings()
  logging_config.py            # configure_logging(level)
  api/
    __init__.py
    health.py                  # GET /health
    extractions.py             # POST /api/v1/extractions (legacy contract)
  text_extraction/             # the existing free-text feature (legacy)
    __init__.py
    schemas.py                 # ExtractionRequest, ExtractionResponse (unchanged)
    service.py                 # ExtractionService
    errors.py                  # ProviderUnavailableError, InvalidProviderResponseError
```

**Changes:**
- **Settings:** a `pydantic-settings` `Settings` class reads `.env` and the environment.
  - The existing variable names `GEMINI_API_KEY` and `GEMINI_MODEL` are kept, so the user's `.env` keeps working.
  - Adds `LOG_LEVEL`.
  - The API key is a `SecretStr`, so it never shows up in logs or reprs.
  - Settings are created lazily (`get_settings()`, cached) and never when a module is imported.
- **Domain errors:** the service translates provider exceptions into domain exceptions, and the API layer maps domain exceptions to HTTP.
  - `GoogleAPIError` → `ProviderUnavailableError` → **503**, with the same detail text as before.
  - A `None` or invalid structured output → `InvalidProviderResponseError` → **502** `"AI provider returned an invalid response."`. This replaces the previous unhandled 500.
- **Missing configuration:** if the provider key or model is missing when the endpoint is called, the response is **503** `"AI provider is not configured."`. Before, the app failed to import at all.
- **Logging:** `logging` replaces `print()`. Log lines record the start and end of a request and the latency, never the request text or the API key.
- **Entry point:** `uv run uvicorn findora.main:app --reload`.
- **Build system:** `pyproject.toml` gets a `[build-system]` section (the `uv_build` backend) so that uv installs `findora` into the venv.
- `list_gemini_models.py` moves to `scripts/list_gemini_models.py` and reads the key through `Settings`.

## Files and components affected

| File | Change |
|---|---|
| `main.py`, `extraction_service.py`, `schemas.py`, `list_gemini_models.py` | Moved into `src/findora/...` and `scripts/` (with `git mv`, so history is kept) |
| `src/findora/**` | New package as above |
| `tests/` | The T02 tests are updated **only** in their import paths; their assertions stay unchanged. New unit tests for settings, error mapping and the `None` → 502 path |
| `pyproject.toml` | `pydantic-settings` dependency; build system; ruff `src` setting |
| `docs/adr/0004-src-package-layout.md` | New ADR |
| `CLAUDE.md` | Commands and architecture sections updated |
| `.env.example` | Adds `LOG_LEVEL` |

## New concepts

- **The `src` layout and editable install:** comparable to a Composer PSR-4 autoload of `src/` with the namespace `Findora\`. `uv sync` installs the package in editable mode, much like `composer dump-autoload`.
- **pydantic-settings:** a typed configuration object that loads `.env`. It's like Laravel's `config()` and `env()`, except each value is validated and typed. `SecretStr` is similar to Laravel's `#[SensitiveParameter]` or Symfony's secret redaction.
- **Domain exceptions and HTTP mapping:** like throwing a custom exception in a Laravel service and rendering it in `Handler::render` / `withExceptions`, or using a Symfony `ExceptionListener`.
- **`logging`:** the standard-library equivalent of Monolog: `getLogger(__name__)` creates a named channel per module.

## Testing strategy

- The T02 characterization tests must pass with **unchanged assertions**. This is what proves the contract is preserved.
- New tests:
  - settings load from environment variables and work without a `.env` file
  - a missing key returns 503 "not configured"
  - `None` output returns 502
  - the logs never contain the request text or the API key (checked with `caplog`).

All tests are offline.

## Acceptance criteria

1. The code lives in `src/findora/`, and the root no longer has `main.py`, `extraction_service.py` or `schemas.py`.
2. `uv run uvicorn findora.main:app` starts without API keys, and `GET /health` returns 200. This is checked with a TestClient smoke test plus a manual startup check.
3. The T02 characterization tests pass with unchanged assertions.
4. A `None` structured output returns 502 with a clear detail, and a missing configuration returns 503. Both are covered by tests.
5. No `print()` calls remain in `src/`. The logs contain neither API keys nor input text.
6. ADR-0004 exists. CLAUDE.md describes the new commands and layout correctly.
7. `ruff check`, `ruff format --check` and `pytest` pass. Review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

Invoice code, DB, Docker, LangChain `init_chat_model`, which comes in T09. The legacy service stays on `ChatGoogleGenerativeAI`.

## Escalation points

- A `uv_build` incompatibility with the installed uv version (falling back to `hatchling` needs approval).
- Any change to the HTTP contract beyond the error cases documented above.

## Implementation notes

- **Move:** files were moved with `git mv`: `main.py` → `src/findora/main.py`, `extraction_service.py` → `src/findora/text_extraction/service.py`, `schemas.py` → `src/findora/text_extraction/schemas.py`, `list_gemini_models.py` → `scripts/`.
- **`ExtractionService` constructor:** it now receives the structured-output runnable (constructor injection), and `build_gemini_extraction_service()` creates the real one. This is what makes the real service unit-testable with a fake `RunnableLambda`, with no network involved.
- **Dependency chain:** `get_extraction_service(settings=Depends(get_settings))` raises `ProviderNotConfiguredError` when the key or model is missing. The service itself is cached per `(api_key, model)`. The exceptions `lru_cache` doesn't cache are handled by the explicit config check.
- **Extra file `api/error_handlers.py`** (not in the original spec table): app-level exception handlers are needed because `ProviderNotConfiguredError` is raised inside a dependency, outside the route body.
- **Characterization tests:** only import paths changed (`findora.main`, `findora.api.extractions`). The conftest `FakeExtractionService` now honours the new service contract: it translates `GoogleAPIError` into `ProviderUnavailableError`, as the real service does. The real translation is tested in `tests/test_text_extraction_service.py`. Together these keep the original `GoogleAPIError → 503` assertion meaningful.
- **Contract regression caught:** adding `-> dict[str, str]` to `/health` changed its OpenAPI response schema, and the snapshot test caught it. The fix was `response_model=None`, which keeps the type hint and the original documented schema.
- **Logging:** logging is configured in the FastAPI `lifespan` hook at startup, not at import. Log messages record the length and latency of each request, never the text or any key.
- **Manual check:** `env -u GEMINI_API_KEY -u GEMINI_MODEL uv run uvicorn findora.main:app` starts, and `GET /health` returns 200 `{"status":"ok"}`.
- **`python-dotenv`** stays in the dependencies: pydantic-settings uses it to read `.env`. The legacy explicit `load_dotenv()` call was removed.
- **`pydantic-settings`** was added at `>=2.16.4` (pre-approved).
- **Review round 1 (CHANGES_REQUESTED) and how each finding was resolved:**
  1. *Important.* With the default `json_schema` method, Gemini's `with_structured_output` raises `OutputParserException` on malformed or mismatched output, and `ModelRefusalError` on a refusal, instead of returning `None`. That path was still an unhandled 500. **Fixed:**
     - Both exceptions now become `InvalidProviderResponseError` (502).
     - The generic langchain-core `ModelError` family (rate limits, timeouts, connection errors) now becomes `ProviderUnavailableError` (503), alongside `GoogleAPIError`.
     - Only the exception *type* is logged, because parser messages can echo the model output.
     - New tests cover parser failure (including that nothing leaks into logs), refusal, and a generic model error.
  2. *Minor.* The lifespan read the real `.env` from the current directory, so the "no configuration" tests depended on the developer machine. **Fixed** with an autouse `isolated_settings` fixture: each test runs from an empty temporary directory, with the Findora variables removed and a fresh `get_settings` cache.
  3. *Minor.* `LOG_LEVEL=info` was rejected. **Fixed** with a case-normalising validator, and a test.
  4. *Nit.* The conftest fake translates errors itself. Accepted, as documented above.
- **Review round 2: APPROVE, 2 minor findings and 2 nits.**
  1. *Minor.* Catching the whole `ModelError` family turned permanent errors into 503 "temporarily unavailable", an HTTP contract change the spec didn't cover. These are auth (401), permission (403), not-found and invalid-request (400/404) and context overflow. **Fixed by narrowing:** only transient errors map to 503:
     - `GoogleAPIError` (Gemini 5xx, the original mapping)
     - `ModelRateLimitError`
     - `ModelTimeoutError`
     - `ModelConnectionError`

     Non-transient errors stay unmapped, exactly as before T03. A test asserts that an authentication error is not mapped.
  2. *Minor.* The comment overstated what was caught. **Fixed:** the comment now says the LangChain types cover providers *that raise them*. The remaining unhandled 500 paths (auth, unknown model, invalid request, transport errors that Gemini doesn't classify) are unchanged from before T03, and are left for T09's provider-agnostic error handling.
  3. *Nit.* The error paths didn't log latency. **Fixed.**
  4. *Nit.* There is no `caplog` test for the API key. Accepted: the service never receives the key (it is injected into the client only by `build_gemini_extraction_service`), and `test_api_key_is_hidden_in_repr` covers settings.

## Completion report

- **Status:** done
- **Changed files:**
  - Moved (git mv): `main.py`, `extraction_service.py`, `schemas.py` → `src/findora/...`; `list_gemini_models.py` → `scripts/`
  - New:
    - `src/findora/{__init__,config,logging_config}.py`
    - `src/findora/api/{__init__,health,extractions,error_handlers}.py`
    - `src/findora/text_extraction/{__init__,errors}.py`
    - `tests/{test_config,test_api_errors,test_text_extraction_service}.py`
    - `docs/adr/0004-src-package-layout.md`
  - Modified: `pyproject.toml` (build system, ruff `src`, pydantic-settings), `uv.lock`, `tests/conftest.py`, the T02 test import lines, `CLAUDE.md`, `.env.example`, `ROADMAP.md`, the ADR index.
- **Key code paths:**
  - Request flow: `POST /api/v1/extractions` → `get_extraction_service(settings=Depends(get_settings))` → `ExtractionService.extract()`.
  - The service translates provider errors into domain errors, and `api/error_handlers.py` maps those to 502/503.
  - The `lifespan` hook configures logging at startup.
- **Decisions:**
  - Constructor injection of the structured-output runnable, so a fake can stand in.
  - Settings injected through `Depends`.
  - Only transient provider errors map to 503.
  - `response_model=None` on `/health` keeps the OpenAPI contract unchanged.
- **Quality gates:**
  - ruff check ✔
  - ruff format ✔ (39 files)
  - pytest: 26 passed, 0 skipped (isolated from `.env` and the environment)
  - Manual uvicorn startup without keys → `/health` 200
- **Code review:**
  - Round 1: CHANGES_REQUESTED. 1 important finding (parser exceptions → 500) and 2 minor, all fixed.
  - Round 2: APPROVE. 2 minor findings and 2 nits. The mapping was narrowed to transient errors, the comment was corrected, latency is now logged on error paths, and the API-key caplog nit was accepted with a reason.
- **QA:** OVERALL PASS. AC1–AC7 PASS.
- **Open issues / skipped checks:** permanent provider errors (auth, unknown model, invalid request) are still unhandled 500s, as before T03. Deferred to T09.
- **Commit:** see `git log` (subject `T03: ...`).
