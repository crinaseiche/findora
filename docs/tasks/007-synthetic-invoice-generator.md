# T07: Synthetic invoice generator v1 and gold dataset v1

- **Status:** planned
- **Batch:** 2
- **Related ADRs:** [0001](../adr/0001-two-stage-scope-invoices-first.md), [0002](../adr/0002-llm-provider-and-cost-policy.md)
- **Product requirements:** [R1, R3, R5, R6, R13, R14](../PRODUCT_VISION.md)
- **Owner decisions (2026-12-09):** delivery date, structured addresses, `Decimal` amounts and a ±0.01 tolerance were added to the vision. Confirmed duplicates block approval, and potential duplicates are warnings. 20 clean and 12 seeded invoices are enough for the baseline.

## Problem

Extraction can't be built or measured without invoices whose correct values are known. Validation effectiveness (R14) also needs invoices that contain known, deliberate errors. There is no invoice data model, no dataset and no generator yet.

## Approach and why

**1. Domain model, the single source of truth for invoice fields.** `src/findora/invoices/models.py` holds Pydantic models for the full R3 field set:
- **`Invoice`:**
  - `invoice_number`, `issue_date`, `delivery_date`, `due_date`, `currency`
  - `supplier: Party`, `customer: Party`
  - `bank: BankDetails`
  - `line_items: list[LineItem]`
  - `net_total`, `vat_total`, `gross_total`
- **`Party`:** `name`, `street`, `postal_code`, `city`, `country_code`, `vat_id`.
- **`BankDetails`:** `iban`, `bic`, `bank_name`.
- **`LineItem`:** `description`, `quantity`, `unit_price`, `vat_rate`, `net_amount`.
- **Types:**
  - Amounts are `Decimal`, never `float`.
  - Dates are `datetime.date`.
  - Every field is optional (`None` = not on the document), so the same model can describe incomplete extractions and seeded "missing field" invoices.
- **Why structured addresses:** they make extraction accuracy measurable per field.
- T09 reuses this model, or derives its extraction schema from it, so the gold data and the extraction output always have the same shape.

**2. Rule ID catalogue.** `src/findora/invoices/rules.py` defines `RuleId`, a `StrEnum`, with the proposed severity of each rule. The rules themselves are implemented in T11. The catalogue exists now so that seeded invoices can be labelled with the issues they should trigger.

| Rule ID | Checks | Proposed severity |
|---|---|---|
| `line_net_mismatch` | line net amount = quantity × unit price | error |
| `net_total_mismatch` | net total = sum of line net amounts | error |
| `vat_total_mismatch` | VAT total = net total × VAT rate | error |
| `gross_total_mismatch` | gross total = net total + VAT total | error |
| `required_field_missing` | required fields are present | error |
| `due_date_before_issue_date` | due date ≥ issue date | error |
| `iban_invalid` | IBAN mod-97 checksum | error |
| `customer_mismatch` | the customer is Nordvale Distribution GmbH | error |
| `vat_id_invalid` | DE VAT ID format and check digit | warning |
| `vat_rate_unexpected` | the VAT rate is not 19% in the domestic v1 scenario | warning |
| `duplicate_invoice_confirmed` | a stored, non-rejected invoice has the same supplier, invoice number, issue date and gross total (needs stored invoices) | error |
| `duplicate_invoice_suspected` | same supplier and invoice number, but other key values differ (needs stored invoices) | warning |

The owner confirmed the duplicate severities. The others are final only when T11 is accepted.

**3. Generator.** It lives in `scripts/invoice_generator/` and is run with `uv run python -m scripts.invoice_generator --seed 7 --out datasets/invoices/v1`.
- It uses **Faker** (`de_DE` locale) for supplier data and **ReportLab** to draw the PDF.
- It is **deterministic**:
  - Faker is seeded.
  - ReportLab runs with `invariant=1`, so the PDF has no timestamp or random ID.
  - The same seed therefore produces byte-identical files.
- **v1 constraints:**
  - one fixed layout, A4, single page, English labels, EUR
  - 1–8 line items
  - VAT is 19% on every line
  - no discounts
  - the customer is always Nordvale Distribution GmbH, with fixed synthetic details defined in one place
- **Synthetic data:**
  - IBANs carry a valid checksum, and VAT IDs a valid check digit.
  - Bank names come from a small fixed list of fictional names.
  - E-mails use `.example` domains.
- **Rounding:** `ROUND_HALF_UP` to 2 decimals, per line and per total. T11 allows a ±0.01 EUR tolerance.

**4. Dataset v1.** It is committed under `datasets/invoices/v1/`:
- `NNNN.pdf` and `NNNN.json` per invoice. The JSON is the gold file: `document_id`, `split`, `gold` (an `Invoice`) and `expected_issues` (a list of `{rule_id, field}`).
- `manifest.json`: dataset version, generator version, seed, and the SHA-256 of each file.
- **Clean invoices:** 20, with `expected_issues: []`.
- **Error-seeded invoices:** 12, one for each rule ID above.
  - The PDF shows the error and the gold file holds the printed values. Extraction accuracy therefore stays measurable against what the document says.
  - **Duplicate rules:** both seeded invoices refer to a clean invoice, through `duplicate_of` in the gold file.
    - `duplicate_invoice_confirmed` repeats its supplier, number, issue date and gross total.
    - `duplicate_invoice_suspected` repeats its supplier and number, with a different gross total.
- **Splits in `manifest.json`:**
  - `smoke`: 5 fixed clean invoices, the ADR-0002 default for paid runs.
  - `clean`
  - `seeded`

PDFs are about 5 KB each, so committing them is cheaper than a dataset tool. DVC stays in T29.

## Files and components affected

| File | Change |
|---|---|
| `pyproject.toml`, `uv.lock` | `faker` and `reportlab` in the **dev** group, because only the generator needs them, not the runtime image |
| `src/findora/invoices/{__init__,models,rules}.py` | New: domain model and rule catalogue |
| `scripts/__init__.py`, `scripts/invoice_generator/` | New: generator (layout, data, error seeding, CLI) |
| `datasets/invoices/v1/` | New: 32 PDFs, 32 gold files and the manifest |
| `tests/invoices/`, `tests/test_invoice_generator.py` | New |
| `README.md`, `CLAUDE.md` | How to regenerate the dataset |

## New concepts

- **Gold dataset:** hand-verified expected outputs, comparable to PHPUnit fixtures, but used to *score* a model rather than to pass or fail a test.
- **Error seeding:** errors injected on purpose to measure whether a detector catches them. This is the idea behind mutation testing (as in Infection for PHP), applied to data.
- **`Decimal`:** exact base-10 arithmetic, comparable to `brick/money` or bcmath in PHP.

## Testing strategy

- **Model tests:**
  - Amounts survive a JSON round trip exactly, serialised as strings, so no float rounding enters the gold files.
  - Optional fields accept `None`.
- **Clean invoices:** for each one, the arithmetic is consistent, the IBAN checksum and VAT ID check digit are valid, the customer is Nordvale and `due_date >= issue_date`. These tests are a reference for the T11 rules.
- **Seeded invoices:** each violates exactly the rule in its `expected_issues` and no other.
- **Determinism:** generating twice with the same seed into a temporary directory gives byte-identical PDFs and gold files.
- **Dataset integrity:** the committed dataset matches `manifest.json` (hashes, counts, splits). Every PDF is a single page, and its text layer contains the invoice number and the gross total. pypdf, already a dependency, is used only to check this.
- **No network or LLM calls.**

## Acceptance criteria

1. `faker` and `reportlab` install on Python 3.14 into the dev group only. The runtime image does not contain them.
2. `findora.invoices.models` covers the full R3 field set, with `Decimal` amounts and `date` dates, and `findora.invoices.rules` defines the 12 rule IDs with their severities.
3. One command regenerates the dataset. The same seed gives byte-identical output, and a test proves this.
4. `datasets/invoices/v1/` contains 20 clean and 12 seeded invoices. Every seeded invoice is labelled with its expected issue and triggers no other.
5. Every invoice has supplier, customer (Nordvale), bank details and 1–8 line items at 19% VAT, with consistent arithmetic in clean invoices.
6. `manifest.json` lists version, seed, file hashes and the `smoke`, `clean` and `seeded` splits, and a test checks it against the files.
7. No real organisation data: Faker plus fixed fictional values, and `.example` domains.
8. Ruff and pytest pass. Review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

Validation rule implementation (T11). Other layouts, discounts, multiple VAT rates and multi-page invoices (T22, T31, T32, T23). Database storage of the dataset.

## Escalation points

- `faker` or `reportlab` does not install on Python 3.14.
- ReportLab output is not byte-deterministic even with `invariant=1`. Fallback: compare the extracted text instead of the bytes, after owner approval.

## Implementation notes

## Completion report
