# ADR-0002: LLM provider selection and API cost policy

- **Status:** Accepted. Concrete model IDs are **pending verification in T09**.
- **Date:** 2026-12-09
- **Task:** T01 (policy). T09 and T10 implement it.

## Context

- The Gemini free tier has caused significant rate limitations, even for short text requests.
- The project owner is willing to buy a small amount of Anthropic Claude API credit (about $5–10 at first). Costs therefore have to stay under control during development and evaluation.
- Cost efficiency is also a project goal in its own right. Following Filip Tasadan's invoice extraction talk, we want to report accuracy, latency and cost per 1,000 pages from measured results.

## Decision

### Providers
- **Gemini stays a supported provider.** The legacy endpoint keeps using it.
- **Anthropic Claude is added as an alternative provider in T09**, when real invoice extraction starts.
- Provider and model are selected through environment variables (for example `FINDORA_LLM_PROVIDER`, `FINDORA_LLM_MODEL`, `FINDORA_LLM_TIMEOUT_S`, `FINDORA_LLM_MAX_RETRIES`), using LangChain's `init_chat_model`.
- **No silent model or provider switching.** There are no fallback chains. The configured model is the only model used, and a failure is reported, not rerouted.

### Model selection (T09)
- Before any model ID is chosen, check its availability, structured-output support, current pricing and rate limits against the official provider documentation.
- Start with the cheapest model that passes a structured-extraction smoke test.
- Record the findings and the date they were checked in this ADR or in a follow-up ADR.

### Cost controls
- **Timeouts** apply to every LLM call.
- **Transport retries** happen only on rate-limit (429), server (5xx) and timeout errors. They are bounded, with exponential backoff and jitter. These are separate from the validation retries introduced in T18.
- **Per-extraction metering:** input tokens, output tokens, provider, model, prompt version, latency, and **estimated** cost.
  - Estimated cost comes from a versioned price table that records the source URL and the date it was checked.
  - Estimated and actual (billed) costs are always labelled separately.
- **Evaluation limits:** maximum documents, maximum API calls and a maximum estimated cost per run. The runner shows a pre-flight cost estimate and stops cleanly when a limit is reached. Partial results are marked as partial.
- **Confirmed evaluation defaults:** 5 documents and an **estimated cost cap of $0.50** per run.
- Evaluations start with small datasets.

### Paid calls are opt-in
- The default automated test suite never calls an external LLM API. It uses fake or mock chat models.
- Real-API tests are marked `@pytest.mark.live`. They are deselected by default and run only when both `-m live` is passed **and** `FINDORA_ALLOW_PAID_CALLS=1` is set.
- CI receives no LLM API keys and never runs live tests.
- The review and QA agents never run live tests or evaluations.
- A Claude Code `PreToolUse` hook asks for human confirmation before Bash commands that match known paid-call triggers:
  - `FINDORA_ALLOW_PAID_CALLS`
  - a pytest `-m` expression that selects `live`
  - `evals.run` / `evals/run.py`

  It is a backstop, not a complete guarantee. For example, it cannot see an HTTP request to a running app that holds real keys. The primary protection is the in-code opt-in and the rules in the agent prompts.
- Every real API call during development needs explicit approval from the project owner.

### Data and secrets
- Development and evaluation use only synthetic documents.
- API keys live only in `.env`, which is gitignored. `.env.example` lists variable names with empty values. Secrets are never committed.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Gemini free tier only | No cost | Rate limits observed in practice block evaluation |
| A paid frontier model for everything | Best quality | Burns a small budget quickly; the cost-efficiency goal is lost |
| Automatic fallback to another model on failure | Higher availability | Hides cost and quality changes; makes evaluations non-reproducible |
| **Configurable providers, cheap model first, explicit opt-in for paid calls** | Controlled cost, reproducible evaluations, provider-agnostic | Requires metering and guard code |

## Consequences

- T09 adds `langchain` (for `init_chat_model`) and `langchain-anthropic`.
- Evaluation results always record provider, model, prompt version, strategy, dataset version and git SHA.
- The cost-per-1,000-pages figure is reported as **estimated** unless billing data is available.
