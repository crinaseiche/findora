# Findora Roadmap

Findora is growing step by step into an **AI-powered Document Intelligence Platform**, in two separate stages. [`docs/PRODUCT_VISION.md`](docs/PRODUCT_VISION.md) defines the product requirements (R1–R15) that the tasks below implement.

| Stage | Scope | State |
|---|---|---|
| **Stage 1: Intelligent Invoice Extraction** | Upload → Read → Extract → Validate → Store → Review, plus evaluations | **Active** |
| **Stage 2: Agentic Business Assistant** | RAG, SQL tools, conversational agent, MCP | **Not active**: roadmap only, see [ADR-0001](docs/adr/0001-two-stage-scope-invoices-first.md) |

Related documents:
- Product requirements: [`docs/PRODUCT_VISION.md`](docs/PRODUCT_VISION.md)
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

Invoice scope v1: single-page, English, EUR, digitally generated synthetic invoices. The customer is always the fictional Nordvale Distribution GmbH (Germany). The initial scenario is domestic invoices at 19% VAT.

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
| T06B | README, pull request workflow and Docker CI | [006b](docs/tasks/006b-readme-pr-workflow-docker-ci.md) | done |

### Batch 2: Invoice extraction and baseline evaluation (T07–T10)

Approved on 2026-12-09 for T07 and T08. The owner reviews the results before T09, and model selection and API configuration (Anthropic first) are decided together.

| Task | Title | Spec | Status |
|---|---|---|---|
| T07 | Synthetic invoice generator v1 (Faker + ReportLab) and gold dataset v1 | [007](docs/tasks/007-synthetic-invoice-generator.md) | done |
| T08 | PDF reading: pdfplumber compared with pypdf (ADR-0006) | [008](docs/tasks/008-pdf-reading.md) | done |
| T09 | Invoice schema and LangChain extractor (Gemini + Claude, cost metering) | [009](docs/tasks/009-invoice-extractor.md) | done |
| T10 | Evaluation harness v0 and baseline (budget limits, pre-flight estimate) | [010](docs/tasks/010-evaluation-harness.md) | done |

Scope notes from the product vision:
- **T07:** every invoice has header, supplier, customer (Nordvale), bank details and line items, with one VAT rate (19%) and no discounts. The dataset also has **error-seeded variants**, each labelled with the validation issues it should trigger, so T17 can measure validation effectiveness (R14).
- **T09:** the invoice schema covers the full R3 field set.
- **T10:** reports field accuracy, **completeness**, latency and estimated cost. Validation effectiveness waits for T11 and is measured in T17.

### Batch 3: Validation, persistence and LangGraph workflow (T11–T13)

| Task | Title | Status |
|---|---|---|
| T11 | Deterministic validation rules | planned |
| T12 | Persistence of extraction runs, invoices and validation issues | planned |
| T13 | LangGraph workflow v1 and the upload endpoint | planned |

Scope notes from the product vision:
- **First step, before T11** (approved on 2026-12-29, not started): a small dataset version with absent fields, to measure hallucination. See the [T10 analysis](docs/tasks/010-evaluation-harness.md#baseline-analysis-2026-12-29).
- **T11:** validation is a pure function, independent of the graph, so the review API can run it again. Every issue has a severity: `error` (critical, blocks approval) or `warning` (can be overridden with a reason). The rules include arithmetic, required fields, dates, the IBAN checksum, the VAT ID format, "the customer is Nordvale", confirmed duplicates (`error`) and potential duplicates (`warning`) (R5, R6).
- **T12:** stores the invoice status (`pending_review` → `approved` | `rejected`), the correction history and the review decisions (approval, rejection, warning overrides), each with reviewer, time and reason (R11).
- **T13:** the workflow ends in `pending_review`. It never approves an invoice itself (R7).

### Batch 4: Functional MVP (T14–T17)

| Task | Title | Status |
|---|---|---|
| T14 | Read API | planned |
| T15 | Review and correction API (original extraction preserved, revalidation, approve and reject) | planned |
| T16 | Review UI (Jinja2): upload, review queue, PDF side by side with editable data | planned |
| T17 | Graph-level evaluation, README and MVP documentation | planned |

Scope notes from the product vision:
- **T15:** every saved correction triggers revalidation (R9).
  - Approval is blocked while `error` issues are open.
  - Each open `warning` needs an override reason.
  - Rejection needs a reason (R10).
  - V1 has a single trusted local reviewer, identified by name, with no authentication.
- **T16:** the PDF is shown in the browser's built-in viewer next to an editable form, and line items can be added and removed (R8). It uses plain JavaScript or HTMX, not a SPA framework. If the task turns out too large, it is split into a T16A.
- **T17:** adds **validation effectiveness**, measured with the error-seeded invoices from T07, and timing per workflow step (R14).

### Batch 5: Incremental enhancements (T18–T30, to be prioritised later)

| Task | Title | Status |
|---|---|---|
| T18 | Bounded retry with validation feedback | planned |
| T19 | LangGraph checkpointing (PostgresSaver), committed learning objective | planned |
| T20 | Human-in-the-loop with `interrupt()` and resume: moves the MVP review gate into the graph (committed learning objective) | planned |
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
| T31 | Discounts (line-level and invoice-level) | planned |
| T32 | Multiple VAT rates on one invoice | planned |
| T33 | Invoices in other languages | planned |
| T34 | Invoices in other currencies | planned |

**Complexity ladder** (agreed order, [product vision](docs/PRODUCT_VISION.md#complexity-ladder-after-v1)): layouts (T22) → discounts (T31) → multiple VAT rates (T32) → multi-page (T23) → scanned (T26) → languages (T33) → currencies (T34). Each step adds a new gold dataset version and an evaluation against the previous baseline.

T19 and T20 are committed learning objectives. They stay on the roadmap even though the MVP does not need them.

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

## Long-term vision (not approved)

These are outside the MVP and need explicit approval before any work starts:
- Email ingestion
- ERP integration
- Other document types (credit notes, delivery notes, purchase orders)
- Dashboards and reporting
- The AI business assistant with RAG (Stage 2, below)

## Stage 2: Agentic Business Assistant (not active)

Possible scope, not to be implemented until Stage 1 is functional, tested and approved:
- RAG and embeddings (pgvector in the same PostgreSQL)
- Knowledge base ingestion (supplier contracts, procurement policies)
- A read-only SQL tool over invoice data
- A LangGraph agent with tools
- A conversational UI with streaming
- An MCP server exposing Findora tools

The assistant will be a separate module or app and will not be mixed into the invoice extraction workflow.
