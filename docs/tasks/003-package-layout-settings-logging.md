# T03: `src/findora/` package layout, settings and logging

- **Status:** planned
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
