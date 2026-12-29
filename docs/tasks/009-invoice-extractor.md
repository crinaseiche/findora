# T09: Invoice schema and LangChain extractor (Gemini and Claude, cost metering)

- **Status:** in progress (AC7: the token counts of the live smoke test are not recorded)
- **Batch:** 2
- **Related ADRs:** [0002](../adr/0002-llm-provider-and-cost-policy.md), which this task completes with the verified model IDs
- **Product requirements:** [R3, R4, R11, R15](../PRODUCT_VISION.md)
- **Owner decision (2026-12-09):** start with **Anthropic only**. Verify the available models, structured-output support and pricing before selecting a model or making any paid call. The owner reviews T07 and T08 and discusses model selection and API configuration before T09 starts.
- **Owner decisions (2026-12-10), after the model research:**
  - **Model:** Claude Haiku 5.5 (`claude-haiku-5-5`) for the smoke test and the T10 baseline, starting at effort `low`.
  - **Schema:** an LLM-facing schema in which every field is a required string (`""` = not on the document), sent with native structured output (`method="json_schema"`). A deterministic mapper converts it to the domain `Invoice`.
  - **The mapper must distinguish missing values from invalid values** and must not silently lose information.
  - **Dependency upgrade:** `langchain-anthropic` needs a newer `langchain-core`. Approved, provided the legacy Gemini endpoint is verified unaffected.
  - **Paid calls:** the existing safeguards stay. Implementation pauses before the first paid call, so the owner can configure the credentials and approve the smoke test.

### Research findings (2026-12-10) that shape the design

Sources: Anthropic's models overview, pricing, rate-limits and structured-outputs pages, and the `langchain-anthropic` source.
- **Schema limits:** structured outputs allow at most 24 optional properties and 16 union-typed (nullable) properties per request. The domain `Invoice` has about 30 nullable fields, so it cannot be sent as is.
- **`with_structured_output` method:** LangChain's default `function_calling` forces a tool call, which LangChain warns is unsupported when thinking is on (Haiku 5.5 thinks adaptively by default). `json_schema` maps to the API's `output_config.format`.
- **Effort:** Haiku 5.5's default effort is `medium`; thinking tokens are billed as output.
- **ChatAnthropic defaults:** no timeout, `max_tokens` = the model maximum (128K), `max_retries` = 2. Haiku 5.5 rejects `temperature`, `top_p` and `top_k`; LangChain omits them when unset.
- **Refusals** arrive as HTTP 200 with `stop_reason: "refusal"`.

## Problem

There is no invoice extraction. ADR-0002 promises:
- provider and model chosen through environment variables, with Gemini and Claude
- a timeout on every call
- bounded transport retries
- metering of tokens, latency and estimated cost per extraction.

None of it exists yet. The legacy service is hard-wired to Gemini and records no usage.

## Approach and why

**1. Settings.** New optional fields in `Settings`, documented in the example env file:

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

**Plan (2026-12-10):** settings → factory → schema, prompt and mapper → metering and pricing → extractor → offline tests → ADR-0002 → review and QA → pause before the live smoke test.

**Dependencies.**
- Added `langchain` 1.5.3 (for `init_chat_model`) and `langchain-anthropic` 1.9.0; both install on Python 3.14.
- `langchain` brings `langgraph` 1.3.0, which T13 needs anyway.
- Upgraded `langchain-core` 1.8.4 → 1.9.3, which `langchain-anthropic` 1.9 requires (owner-approved).
- `langchain-google-genai` 4.5.2 and `google-genai` are unchanged.
- New transitive dependencies: `anthropic` 2.19.0, `jiter`, `docstring-parser`, `ormsgpack`.

**Legacy Gemini endpoint unaffected.**
- No file under `src/findora/text_extraction/`, `src/findora/api/` or `tests/snapshots/` changed.
- The characterization tests, the error-mapping tests and the legacy service tests pass with the upgraded lock (21 tests). They also pass with the previous lock, in a throwaway checkout.
- The legacy Gemini service still builds offline.
- The 17 `langsmith` deprecation warnings under Python 3.14 appear with both locks, so the upgrade did not introduce them.

**Decisions.**
- **Schema (owner decision):** `ExtractedInvoice` makes every field a required string. `""` means "not on the document".
  - A test proves the generated schema has no optional properties and no `anyOf`/`oneOf`, and that it covers every domain `Invoice` field.
- **Mapper:**
  - **Missing:** `""` or blank becomes `None` and is listed in `missing_fields`.
  - **Invalid:** a value in the wrong format becomes `None`, and the original string is kept verbatim in `invalid_values` with a reason.
  - **No repairs:** ambiguous formats such as `1.404,84` or `19%` are never repaired.
  - **Lossless normalisations only:** whitespace is stripped, and spaces inside an IBAN are removed and its letters upper-cased.
  - **Format checks belong to T11:** free-text fields such as currency and country code are not reinterpreted.
  - **Paths** are dotted, with 0-based indexes, such as `line_items[2].unit_price`.
- **Native structured output:** `with_structured_output(..., method="json_schema", include_raw=True)`.
  - The offline end-to-end test confirms that the real request carries `output_config.format` and `output_config.effort` together, with no tools, no `tool_choice` and no sampling parameters.
  - LangChain's model profile marks Haiku 5.5 `structured_output: False`. This is informational metadata that `with_structured_output` does not read; Anthropic's documentation lists Haiku 5.5 as supported.
- **New settings:**
  - `FINDORA_LLM_MAX_OUTPUT_TOKENS` (default 4096) bounds the worst-case output and cost per call. Without it, `ChatAnthropic` defaults to the model maximum, 128K tokens.
  - `FINDORA_LLM_EFFORT` is passed for Anthropic only. Setting it for another provider raises `ProviderNotConfiguredError` rather than being ignored silently.
  - The example env file sets `FINDORA_LLM_EFFORT=low`, as the owner decided.
- **Invalid settings fail fast:** an unknown provider or effort is a validation error when the settings load, as `LOG_LEVEL` already is.
- **Unusable output raises `UnusableExtractionError`** (a subclass of `InvalidProviderResponseError`, so it maps to 502).
  - This covers a refusal, `max_tokens`, a parsing error and missing output.
  - It carries the reason, the metering and the raw text, because the failed call was still billed (needed for T10's cost cap and for R11).
- **Transient errors** (429, 5xx including 529 overloaded, timeouts, connection errors) map to `ProviderUnavailableError`, after the SDK's bounded retries. Authentication and invalid-request errors propagate, as in the legacy service.
- **The cost estimate** assumes no prompt caching, which Findora does not enable. Cached tokens would be priced as normal input, an over-estimate.
- **Review findings (2026-12-10):** the reviewer's verdict was APPROVE, with two findings.
  - **Minor, fixed:** a refusal *raised* as `ModelRefusalError` (rather than returned as `parsing_error`) is now metered from its `raw_message` and raised as `UnusableExtractionError("refusal")`, with a test.
    - A raised `OutputParserException` carries no message, so that defensive path stays unmetered.
  - **Nit, recorded as a known limitation:** unusable stop reasons are read from Anthropic's `stop_reason` only.
    - On the Gemini path, a truncated or blocked answer (`finish_reason` `MAX_TOKENS` or `SAFETY`) is still rejected, but it is labelled `parsing_error` or `no_output`.
    - Map `finish_reason` when Gemini is used for extraction.
- **The live test** reads credentials from the repository's env file through `Settings`. The autouse isolation fixture removes the LLM variables from the process environment for every test.

## Completion report

## Completion report
- **Status:** in progress. Everything passes except one part of AC7. On 2026-12-29 the owner ran the live smoke test (invoice 0001, `claude-haiku-5-5`, effort `low`) at an estimated cost of $0.0007048. The test passed. AC7 also asks for the token counts, which were not reported.
  - **Derived, not observed:** the baseline run used 3,213 input tokens for the same invoice, model, prompt and effort. With that input, the reported cost corresponds to exactly 767 output tokens.
  - To close AC7, the owner supplies the counts from the test output, or accepts the derived ones.
- **Changed files:**
  - Code: `src/findora/config.py`, `src/findora/llm/`, `src/findora/invoice_extraction/` (schema, prompts, mapper, pricing, metering, errors, service)
  - Tests: `tests/conftest.py`, `tests/test_config.py`, `tests/llm/`, `tests/invoice_extraction/`, `tests/live/`
  - Dependencies: `pyproject.toml`, `uv.lock`
  - Docs and config: the example env file, ADR-0002, CLAUDE.md, README.md, ROADMAP.md, this spec
- **Key code paths:** `build_invoice_extractor(settings)` → `build_chat_model` (`init_chat_model` with key, timeout, retries, token cap and effort) → `with_structured_output(ExtractedInvoice, method="json_schema", include_raw=True)` → `InvoiceExtractor.extract` → `map_extracted_invoice` and `meter`.
- **Decisions:** see *Implementation notes*.
- **Quality gates:** ruff check ✔ · ruff format ✔ · pytest 587 passed, 7 skipped (DB tests without `FINDORA_TEST_DATABASE_URL`), 1 deselected (the live test). The 17 `langsmith` warnings were already there before the upgrade.
- **Code review:** APPROVE, with one minor finding (fixed) and one nit (recorded as a known limitation). The work tree was unchanged after the review.
- **QA:** OVERALL PASS. AC1–6 and AC8–9 PASS; AC7 was not verifiable at that time; it passed later for the test result and cost (see *Status*). The work tree was unchanged after QA.
- **Open issues and skipped checks:**
  - **Gemini:** `finish_reason` mapping (see the review findings).
  - **Docker:** the Docker build was not re-run locally; the CI job builds it.
- **Commit:** `b9efb39`, made before AC7 with the owner's approval, to preserve the work.
