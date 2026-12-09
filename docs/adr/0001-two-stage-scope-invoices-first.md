# ADR-0001: Two-stage scope, with invoices as the first and only document type

- **Status:** Accepted
- **Date:** 2026-12-09
- **Task:** T01

## Context

Findora started as a small FastAPI service that extracts technologies, locations and a summary from free text using Gemini. The long-term goal is an Agentic Document Intelligence Platform. If structured extraction, RAG, conversational agents and MCP are all built together, there is a real risk of ending up with many unfinished features and nothing that works end to end. The short-term goal is a demonstrable invoice extraction proof of concept in about 1–2 weeks.

Filip Tasadan's presentations inspired the approach. One describes a Read → Extract → Validate pipeline with gold-dataset evaluation. The other describes a conversational assistant built on MCP tools.

## Decision

Development is split into two stages.

**Stage 1, Intelligent Invoice Extraction, is the only active scope.**
- The workflow is Upload → Read → Extract → Validate → Store → Review, plus evaluations.
- Invoices are the only document type. v1 covers single-page, English, EUR, digitally generated synthetic invoices.
- **LangChain is mandatory in the MVP.** It handles LLM integration and structured output.
- **LangGraph is mandatory in the MVP.** It orchestrates the processing workflow as an explicit `StateGraph`.
- Deterministic Python business rules validate the extracted data, separately from the LLM.
- Results go to PostgreSQL. Original extractions are preserved, and human corrections are audited.
- Stage 1 includes **no** RAG, embeddings for retrieval, vector database or conversational assistant.

**Stage 2, the Agentic Business Assistant, is a roadmap item only.** It may later include RAG, a knowledge base, SQL tools, a conversational agent and MCP. It will not be implemented until Stage 1 is functional, tested and explicitly approved, and it will not be mixed into the extraction workflow.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Build extraction and assistant together | Broad demo | High risk of nothing working end to end in 2 weeks |
| Keep the job-posting domain | Already started | Weak deterministic validation rules; fuzzier evaluation |
| **Invoices first, assistant later** | Strong validation rules (arithmetic), clear field-level evaluation, matches Filip's proven approach | Current free-text endpoint is not part of the new domain |

## Consequences

- The existing `POST /api/v1/extractions` endpoint is kept with an unchanged contract as a legacy feature. A later ADR may deprecate it.
- Stage 1 still makes choices that keep Stage 2 possible: normalised invoice tables, PostgreSQL (pgvector later), a provider-agnostic model factory, and the workflow isolated in its own module.
- Anything outside Stage 1 scope needs explicit approval.
