# ADR-0004: `src/findora/` package layout, typed settings and domain errors

- **Status:** Accepted
- **Date:** 2026-12-09
- **Task:** T03

## Context

Findora started as three flat modules in the repository root: `main.py`, `extraction_service.py` and `schemas.py`. Stage 1 adds storage, reading, extraction, validation, workflow and persistence components, and these need a clear home. Configuration was read ad hoc with `os.environ[...]`. Provider-specific exceptions (`GoogleAPIError`) were handled in the HTTP layer.

## Decision

1. **The `src/` layout.** The code lives in `src/findora/` and is installed as the `findora` package by uv. The build backend is `uv_build` (see `[build-system]` in `pyproject.toml`).
   - Code can be imported only as `findora.*`, so tests run against the installed package and not against whatever happens to be on the current directory's path.
   - Planned sub-packages: `api/`, `storage/`, `reading/`, `extraction/`, `validation/`, `workflow/`, `persistence/`.
   - The existing free-text feature lives in `findora/text_extraction/` as a legacy feature (ADR-0001).
2. **Typed settings with pydantic-settings.**
   - `findora.config.Settings` reads environment variables and `.env`.
   - Settings are created lazily through `get_settings()`, which is cached, and are injected with `Depends`.
   - Secrets are `SecretStr`.
   - The existing variable names (`GEMINI_API_KEY`, `GEMINI_MODEL`) are kept.
3. **Domain errors translated at the service boundary.**
   - Services translate provider exceptions into domain errors (`ProviderUnavailableError`, `InvalidProviderResponseError`, `ProviderNotConfiguredError`).
   - `findora.api.error_handlers` maps those domain errors to HTTP status codes in one place, so the API layer doesn't know which LLM provider is behind them.
4. **Logging.** `logging` replaces `print()`, configured at application startup for the `findora` logger namespace. Logs never contain request text or secrets.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Keep a flat layout | No churn | No structure for the coming components; accidental imports from the CWD |
| `src/` + hatchling | Widely used | Adds an extra build-tool dependency; `uv_build` is native to the chosen tool |
| Read `os.environ` directly | Simple | Untyped; fails at import; secrets end up in plain strings |
| Catch provider exceptions in routes | Simple | Couples HTTP to a specific provider; duplicated in every route |

## Consequences

- Entry point: `uv run uvicorn findora.main:app`.
- The app imports and starts without any LLM configuration. When the extraction endpoint is called without configuration, it returns `503 "AI provider is not configured."`.
- If the structured output is missing or invalid, the response is `502 "AI provider returned an invalid response."`. Previously this was an unhandled 500.
- **HTTP mapping of provider errors:**
  - **502:** missing or invalid structured output, including `OutputParserException` and `ModelRefusalError`.
  - **503 "temporarily unavailable":** transient errors only: Gemini 5xx (`GoogleAPIError`) and LangChain rate-limit, timeout and connection errors.
  - **Unchanged (still unhandled 500):** permanent errors such as authentication, unknown model or invalid request. They are revisited with the provider-agnostic extractor in T09.
- The OpenAPI contract is unchanged. It is guarded by `tests/snapshots/openapi.json`.
- `uv_build` is pinned to `>=0.13.9,<0.14`, matching the uv version currently in use. It needs to be raised when uv is upgraded.
