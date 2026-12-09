# T09: Invoice schema and LangChain extractor (Gemini and Claude, cost metering)

- **Status:** planned
- **Batch:** 2
- **Related ADRs:** [0002](../adr/0002-llm-provider-and-cost-policy.md), which this task completes with the verified model IDs
- **Product requirements:** [R3, R4, R11, R15](../PRODUCT_VISION.md)
- **Owner decision (2026-12-09):** start with **Anthropic only**. Verify the available models, structured-output support and pricing before selecting a model or making any paid call. The owner reviews T07 and T08 and discusses model selection and API configuration before T09 starts.

## Problem

There is no invoice extraction. ADR-0002 promises:
- provider and model chosen through environment variables, with Gemini and Claude
- a timeout on every call
- bounded transport retries
- metering of tokens, latency and estimated cost per extraction.

None of it exists yet. The legacy service is hard-wired to Gemini and records no usage.

## Approach and why

**1. Settings.** New optional fields in `Settings`, documented in `.env.example`:

| Variable | Purpose | Default |
|---|---|---|
| `FINDORA_LLM_PROVIDER` | `google_genai` or `anthropic` | none |
| `FINDORA_LLM_MODEL` | model ID | none |
| `FINDORA_LLM_TIMEOUT_S` | timeout per call | 30 |
| `FINDORA_LLM_MAX_RETRIES` | transport retries, delegated to the provider SDK, which retries only 429, 5xx and timeouts with backoff | 2 |
| `ANTHROPIC_API_KEY` | Claude key, a `SecretStr` | none |

The Gemini key keeps using `GEMINI_API_KEY`. The legacy settings and the legacy endpoint are unchanged.

**2. Model factory.** `src/findora/llm/factory.py`:
- `build_chat_model(settings)` calls LangChain's `init_chat_model`, passing the API key explicitly.
- There is no fallback. A missing provider, model or key raises `ProviderNotConfiguredError`, which is reused.

**3. Extractor.** `src/findora/invoice_extraction/`:
- **`prompts.py`:** the instructions and `PROMPT_VERSION = "invoice-v1"`. A change to the prompt or to a schema description bumps the version.
- **`schema.py`:** the LLM-facing schema, derived from T07's `Invoice`, with a `Field(description=...)` for each field.
  - Amounts are `Decimal`.
  - If a provider rejects the generated JSON schema for `Decimal`, the LLM-facing schema uses strings for amounts, and a deterministic mapper converts them to the domain model. The decision is recorded in the implementation notes.
- **`service.py`:**
  - `InvoiceExtractor(runnable).extract(text) -> InvoiceExtraction`.
  - `InvoiceExtraction` holds the `Invoice`, the raw model output (for R11) and the `Metering`.
  - It uses `with_structured_output(schema, include_raw=True)`, so token usage comes from the raw message's `usage_metadata`.
  - Error mapping follows the legacy service: malformed output, a parsing error or a refusal raise `InvalidProviderResponseError`, and transient errors raise `ProviderUnavailableError`.
  - Request text and model output are never logged.
- **`metering.py`:**
  - **`Metering`:** provider, model, prompt version, input and output tokens, latency in ms, and estimated cost in EUR or USD as the price table states.
  - **`pricing.py`:** a versioned price table. Each model entry records the input and output price per million tokens, the source URL and the date it was checked. An unknown model gives `estimated_cost=None`, never a guess.

**4. Model choice (ADR-0002).**
- Check the available Claude models against Anthropic's official documentation: availability, structured-output support, price and rate limits. Reading the documentation is free.
- The owner selects the model from these findings.
- Gemini stays possible through the provider-agnostic factory, but it is not tested live or used for the baseline in this batch.
- Record the findings and the date in ADR-0002.
- Then run **one live smoke test**: a single extraction of one dataset invoice per approved provider, costing well under $0.05. This needs the owner's approval when it is run.

No endpoint is added. Upload and the workflow come in T13.

## Files and components affected

| File | Change |
|---|---|
| `pyproject.toml`, `uv.lock` | `langchain` (for `init_chat_model`) and `langchain-anthropic`, as ADR-0002 already plans |
| `src/findora/config.py`, `.env.example` | New LLM settings |
| `src/findora/llm/` | New: model factory |
| `src/findora/invoice_extraction/` | New: schema, prompts, service, metering, pricing |
| `tests/invoice_extraction/`, `tests/llm/`, `tests/test_config.py` | New and extended tests |
| `tests/live/test_invoice_extraction_live.py` | New, marked `live` |
| `docs/adr/0002-*.md` | Verified model IDs, prices and date (the decision is unchanged) |
| `CLAUDE.md`, `README.md` | Configuration and architecture |

## New concepts

- **`init_chat_model`:** a provider-agnostic factory, comparable to a Symfony service factory that is selected by configuration.
- **`include_raw=True`:** returns `{raw, parsed, parsing_error}`, so you get the typed result *and* the token usage from one call.
- **The schema is the prompt:** field descriptions are sent to the model, so changing them is a prompt change and is versioned.

## Testing strategy

- **Fakes only in the default suite.** A `RunnableLambda` returns `{raw: AIMessage(usage_metadata=...), parsed: ..., parsing_error: None}`, the same pattern as the legacy tests.
- **Extractor:**
  - Happy path: the parsed invoice is mapped, and the metering values come from the usage metadata.
  - Errors: a parsing error, `parsed=None`, a refusal and transient errors map to the domain errors. No request text appears in the logs.
- **Factory:**
  - Missing provider, model or key → `ProviderNotConfiguredError`.
  - The configured timeout and retries are passed through.
  - No network: construction is tested with `init_chat_model` patched.
- **Pricing:** a known model gives the expected cost for given token counts. An unknown model gives `None`.
- **Live smoke test (Anthropic):** extracts dataset invoice `0001` and checks the invoice number and gross total. It is skipped unless `-m live` **and** `FINDORA_ALLOW_PAID_CALLS=1` are both set.

## Acceptance criteria

1. Provider and model come only from settings. There is no fallback, and a missing configuration raises `ProviderNotConfiguredError`.
2. Every call uses the configured timeout and bounded retries.
3. `InvoiceExtractor` returns an `Invoice` with the full R3 field set, the raw output and `Metering` (provider, model, prompt version, tokens, latency, estimated cost).
4. The price table records a source URL and a checked date for each model. An unknown model produces no estimate.
5. ADR-0002 is updated with the verified model IDs, prices and date.
6. The default suite makes no network calls. The live test is marked `live` and gated by `FINDORA_ALLOW_PAID_CALLS=1`.
7. **After owner approval,** the live smoke test passes for each approved provider, and its tokens and estimated cost are reported. Without approval, this criterion is reported as *pending approval* and the task is not marked `done`.
8. The legacy endpoint, the OpenAPI snapshot and the characterization tests are unchanged.
9. Ruff and pytest pass. Review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

The upload endpoint and LangGraph (T13). Persistence of extraction runs (T12). Validation (T11). Validation-feedback retries (T18). Model comparison (T27).

## Escalation points

- **Any live call** (AC7).
- A candidate model lacks structured-output support, or its price makes the $0.50 evaluation cap impractical.
- `langchain` or `langchain-anthropic` does not install on Python 3.14, or conflicts with `langchain-google-genai`.

## Implementation notes

## Completion report
