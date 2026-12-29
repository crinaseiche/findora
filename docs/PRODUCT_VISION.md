# Findora Product Vision

- **Status:** Accepted by the owner
- **Date:** 2026-12-09
- **Related:** [ROADMAP.md](../ROADMAP.md), [ADR-0001](adr/0001-two-stage-scope-invoices-first.md), [ADR-0002](adr/0002-llm-provider-and-cost-policy.md)

This document states **what** Findora must do and **why**. `ROADMAP.md` says **when**, task specs say **how**, and ADRs record **decisions**. If they disagree, this document wins on requirements and the ADRs win on architecture.

## Vision

Findora is an AI-powered Document Intelligence Platform. It turns unstructured business documents into validated, structured and actionable data.

AI proposes and people decide. Every extracted value can be traced to its source document and checked by deterministic rules. A human approves it before anyone relies on it.

## First use case: supplier invoice processing

- **Company:** **Nordvale Distribution GmbH**, a fictional German distribution company. It is the customer on every v1 invoice.
- **Users:** Nordvale's accounts-payable clerks. They receive supplier invoices as PDFs and need clean, checked data for payment and bookkeeping.
- **Initial scenario:** domestic German supplier invoices at the standard 19% VAT rate.
- **Data:** realistic synthetic data only.
  - Supplier names, VAT IDs, addresses and IBANs are generated and must not belong to real organisations.
  - Use `.example` domains.
  - Nordvale's own details are fixed synthetic values, defined once in the generator.

## V1 requirements (MVP)

### Input
- R1: An accounts-payable clerk uploads invoices manually. Each invoice is a digital (not scanned), single-page PDF, in English, with amounts in EUR.
- R2: The original file is stored unchanged. A re-upload of the same file is detected by its SHA-256 hash.

### Extraction
- R3: Findora extracts the following data:
  - **Header:** invoice number, issue date, delivery date (date of supply, required on German invoices), due date, currency, net total, VAT total, gross total.
  - **Supplier:** name, structured address (street, postal code, city, country code), VAT ID.
  - **Customer:** name, structured address, VAT ID.
  - **Bank details:** IBAN, BIC, bank name.
  - **Line items:** description, quantity, unit price, VAT rate, line net amount.
  - **Amounts:** exact `Decimal` values, never floating point, rounded half-up to whole cents.
- R4: The processing workflow (Read → Extract → Validate → Store) is built with LangChain (LLM access, structured output) and LangGraph (orchestration).

### Validation
- R5: Every extraction is checked automatically by deterministic rules, without an LLM.
  - **Arithmetic rules:**
    - line net amount = quantity × unit price
    - net total = sum of line net amounts
    - VAT total matches the VAT rate
    - gross total = net total + VAT total
    - amounts may differ by at most ±0.01 EUR, for rounding
  - **Business rules:**
    - required fields are present
    - the due date is on or after the issue date
    - the IBAN checksum is valid
    - VAT IDs have a valid format
    - the customer is Nordvale Distribution GmbH
    - **confirmed duplicate** (`error`): a stored invoice that has not been rejected has the same supplier, invoice number, issue date and gross total. Paying it again would be a double payment.
    - **potential duplicate** (`warning`): the same supplier and invoice number, but other key values differ.
- R6: Each finding is an issue with a rule ID, the affected field, a severity and a message.
  - **`error` (critical):** blocks approval.
  - **`warning`:** the reviewer may override it, but must give a reason.

### Human review
- R7: **A human reviews and approves every invoice**, even when validation finds no issues. No invoice reaches `approved` automatically.
- R8: The review screen shows the original PDF next to the extracted data. The data can be edited, including adding and removing line items.
- R9: Findora revalidates automatically after every saved correction. The reviewer always sees the current issues.
- R10: The reviewer approves or rejects every invoice.
  - **Approve:** only possible when the invoice has no open `error` issues. Each open `warning` needs an override reason.
  - **Reject:** for an invoice that is itself incorrect (for example, wrong totals issued by the supplier). A reason is mandatory.
  - Approval, rejection and overrides are recorded with reviewer, time and reason.

### Persistence and audit
- R11: Findora stores these records:
  - the original document
  - each AI extraction run, unchanged, including the raw model output, model, prompt version, tokens, latency and estimated cost
  - the current corrected data
  - the validation results
  - the correction history: field, old value, new value, reviewer and time
  - review decisions: approval, rejection and warning overrides, each with reviewer, time and reason
- R12: The AI extraction is never overwritten. The difference between AI output and approved data stays measurable.

### Evaluation
- R13: Evaluations are reproducible. They use a versioned synthetic gold dataset and record the provider, model, prompt version, dataset version and git SHA.
- R14: Evaluations report these metrics:
  - **Extraction accuracy:** per field and overall, against the gold values.
  - **Completeness:** the share of required fields that were extracted.
  - **Validation effectiveness:** whether the rules detect deliberately seeded errors and avoid false alarms on clean invoices.
  - **Processing time:** per document and per workflow step.
  - **AI cost:** estimated cost per document and per 1,000 pages.
- R15: Cost limits follow ADR-0002: by default 5 documents, a cap of $0.50 estimated cost per run, and only after the owner's approval.

### Out of V1
- Authentication and user management. V1 assumes one trusted local reviewer, identified by a simple name.
- Scanned documents, multi-page invoices, languages other than English, currencies other than EUR, discounts and multiple VAT rates on one invoice.
- Automatic approval, payment, export or ERP posting.

## Complexity ladder (after V1)

Complexity grows one dimension at a time. Each step adds a new version of the gold dataset and gets an evaluation against the previous baseline.

1. Different layouts
2. Discounts (line-level and invoice-level)
3. Multiple VAT rates on one invoice
4. Multi-page invoices
5. Scanned documents (OCR)
6. Other languages
7. Other currencies

The owner agreed this order on 2026-12-09. Batch 5 may still adjust it when it is planned.

## Learning objectives that stay on the roadmap

Findora is also a learning project. These items are planned explicitly, even though the MVP does not depend on them:
- **LangGraph checkpointing** with `PostgresSaver` (T19).
- **Human-in-the-loop with `interrupt()` and resume** (T20). The MVP review gate is a database status. T20 moves that gate into the graph, so the workflow pauses for review and resumes after the decision.

## Long-term vision (not approved, not in the MVP)

- Email ingestion
- ERP integration
- Other document types (for example credit notes, delivery notes, purchase orders)
- Dashboards and reporting
- An AI business assistant with RAG (Stage 2, [ADR-0001](adr/0001-two-stage-scope-invoices-first.md))

These items need explicit approval before any design or dependency work starts.

## Success criteria for the MVP

- An accounts-payable clerk can upload an invoice, compare the extracted data with the PDF, correct it, see it revalidated, and approve or reject it, all in the UI.
- Every invoice in the database can be traced from its original PDF through the AI extraction and each correction to its final approved data.
- A baseline evaluation report exists for these metrics: accuracy, completeness, validation effectiveness, processing time and cost.
- The default test suite and CI make no paid LLM calls.
