# Findora Roadmap

Findora is growing step by step into an **Agentic Document Intelligence Platform**, in two separate stages.

| Stage | Scope | State |
|---|---|---|
| **Stage 1: Intelligent Invoice Extraction** | Upload → Read → Extract → Validate → Store → Review, plus evaluations | **Active** |
| **Stage 2: Agentic Business Assistant** | RAG, SQL tools, conversational agent, MCP | **Not active**: roadmap only, see [ADR-0001](docs/adr/0001-two-stage-scope-invoices-first.md) |

Related documents:
- Methodology: [ADR-0003: controlled agentic development](docs/adr/0003-controlled-agentic-development.md)
- Task specifications: [`docs/tasks/`](docs/tasks/)
- Decisions: [`docs/adr/`](docs/adr/)

Status values:
- `planned`
- `in progress`
- `blocked`
- `done-pending-push`: verified locally; remote CI has not run yet
- `done`

---

## Stage 1: Intelligent Invoice Extraction

Invoice scope v1: single-page, English, EUR, digitally generated synthetic invoices.

### Batch 1: Foundation (T01–T06)

| Task | Title | Spec | Status |
|---|---|---|---|
| T01 | Planning scaffold and agentic development environment | [001](docs/tasks/001-planning-scaffold-and-agentic-environment.md) | done |
| T02 | Characterization tests for existing behaviour | [002](docs/tasks/002-characterization-tests.md) | done |
| T03 | `src/findora/` layout, settings and logging refactor | [003](docs/tasks/003-package-layout-settings-logging.md) | done |
| T04 | Continuous integration (GitHub Actions) | [004](docs/tasks/004-continuous-integration.md) | done |
| T05 | Docker and Docker Compose (app + PostgreSQL) | [005](docs/tasks/005-docker-compose.md) | done |
| T06 | Database layer: SQLAlchemy 2.0 and Alembic | [006](docs/tasks/006-database-layer.md) | done |
| T06A | Foundation and harness hardening | [006a](docs/tasks/006a-foundation-harness-hardening.md) | done |
| T06B | README, pull request workflow and Docker CI | [006b](docs/tasks/006b-readme-pr-workflow-docker-ci.md) | done-pending-push |

### Batch 2: Invoice extraction and baseline evaluation (T07–T10)

| Task | Title | Status |
|---|---|---|
| T07 | Synthetic invoice generator v1 (Faker + ReportLab) and gold dataset v1 | planned |
| T08 | PDF reading: pdfplumber compared with pypdf (ADR-0006) | planned |
| T09 | Invoice schema and LangChain extractor (Gemini + Claude, cost metering) | planned |
| T10 | Evaluation harness v0 and baseline (budget limits, pre-flight estimate) | planned |

### Batch 3: Validation, persistence and LangGraph workflow (T11–T13)

| Task | Title | Status |
|---|---|---|
| T11 | Deterministic validation rules | planned |
| T12 | Persistence of extraction runs, invoices and validation issues | planned |
| T13 | LangGraph workflow v1 and the upload endpoint | planned |

### Batch 4: Functional MVP (T14–T17)

| Task | Title | Status |
|---|---|---|
| T14 | Read API | planned |
| T15 | Review and correction API (original extraction preserved) | planned |
| T16 | Minimal review UI (Jinja2) | planned |
| T17 | Graph-level evaluation, README and MVP documentation | planned |

### Batch 5: Incremental enhancements (T18–T30, to be prioritised later)

| Task | Title | Status |
|---|---|---|
| T18 | Bounded retry with validation feedback | planned |
| T19 | LangGraph checkpointing (PostgresSaver) | planned |
| T20 | Human-in-the-loop with `interrupt()` and resume | planned |
| T21 | Cross-referencing against synthetic supplier master data | planned |
| T22 | Additional invoice layouts, gold dataset v2 | planned |
| T23 | Multi-page invoices: chunk, extract, merge | planned |
| T24 | Background processing | planned |
| T25 | Alternative extraction strategies | planned |
| T26 | Scanned invoices and OCR | planned |
| T27 | Model and provider comparison | planned |
| T28 | Text-field metrics (embedding similarity, LLM-as-judge) | planned |
| T29 | DVC dataset versioning | planned |
| T30 | External baselines (NuExtract, Azure Document Intelligence) | planned |

Each batch runs only after explicit approval. Every batch ends with a learning checkpoint.

---

## LLM budget policy (summary of [ADR-0002](docs/adr/0002-llm-provider-and-cost-policy.md))

- **Providers:** Gemini and Anthropic Claude, chosen through environment variables. The application never switches model or provider silently.
- **Default test suite:** never calls a paid API. It uses fake models.
- **Real-API tests:** opt-in only, through `-m live` **and** `FINDORA_ALLOW_PAID_CALLS=1`.
- **Where paid calls are not allowed:** CI, the review agent and the QA agent.
- **Evaluation defaults:** at most 5 documents and an estimated cost cap of $0.50 per run. A real run still needs explicit approval.
- **Metering:** each extraction records input and output tokens, model, latency and estimated cost.

---

## Stage 2: Agentic Business Assistant (not active)

Possible scope, not to be implemented until Stage 1 is functional, tested and approved:
- RAG and embeddings (pgvector in the same PostgreSQL)
- Knowledge base ingestion (supplier contracts, procurement policies)
- A read-only SQL tool over invoice data
- A LangGraph agent with tools
- A conversational UI with streaming
- An MCP server exposing Findora tools

The assistant will be a separate module or app and will not be mixed into the invoice extraction workflow.
