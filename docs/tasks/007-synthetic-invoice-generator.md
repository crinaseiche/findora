# T07: Synthetic invoice generator v1 and gold dataset v1

- **Status:** done-pending-push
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
| `.gitattributes` | *(Added after review)* `datasets/** -text`, so Git never changes line endings in hashed dataset files |
| `Dockerfile`, `.dockerignore` | *(Added during implementation)* The dev image copies `scripts/` and `datasets/`, so the containerised suite in CI runs the new tests. The runtime image is unchanged |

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

**Plan, then what was built:**
- **Dependencies:** `uv add --group dev faker reportlab` installed Faker 40.69.0 and ReportLab 5.1.3 (plus Pillow, a ReportLab dependency) on Python 3.14, with no pins or workarounds.
- **Domain (`src/findora/invoices/`):**
  - `models.py`: as specified. `extra="forbid"`, so a misspelt field fails loudly.
  - `rules.py`: the 12 rule IDs and severities, plus `REQUIRED_FIELDS`, `EXPECTED_VAT_RATE` (19) and `AMOUNT_TOLERANCE` (0.01).
  - **Two small modules beyond the spec's file list:**
    - `identifiers.py`: IBAN mod-97 and DE VAT ID check digit (ISO 7064 MOD 11,10).
    - `company.py`: `NORDVALE`.

    Both are needed by the generator now and by the T11 rules later, so they live in the domain package instead of the script. The helpers are tested against documented example values (`DE89370400440532013000`, `DE136695976`).
- **Generator (`scripts/invoice_generator/`):**
  - **`data.py`:**
    - A seeded `random.Random` and `Faker("de_DE")` with `seed_instance`.
    - 12 suppliers, so suppliers repeat across invoices, as in reality.
    - 15 warehouse and packaging products.
    - Payment terms of 14 or 30 days.
    - The delivery date is 0–7 days before the issue date.
  - **Fictional banks:** "Musterbank" and "Beispielbank" with bank codes `99xxxxxx`. Those codes lie outside the German regional ranges, so generated IBANs cannot point to a real bank.
  - **`layout.py`:**
    - One A4 layout, `standard-v1`.
    - Dates are printed as `09 Mar 2026`, with a fixed month table so the system locale does not matter. Amounts are printed as `1,234.56`, and IBANs in groups of four.
    - Fields that are `None` are not printed.
    - Every page carries the footer "Synthetic invoice generated for testing. Not a real business document."
    - `invariant=1` makes the output byte-deterministic, so the ReportLab escalation point did not arise.
  - **`dataset.py`:**
    - Builds 20 clean invoices (0001–0020) and 12 seeded invoices (0021–0032), one for each rule.
    - A seeded invoice's totals are kept consistent with its printed (wrong) values, so it breaks only its labelled rule.
    - **Missing required field:** the seeded invoice omits the delivery date (the date of supply, required in Germany).
    - **Unexpected VAT rate:** a consistent one-line invoice at the reduced 7% rate.
    - **Confirmed duplicate (0031):** a copy of 0003 marked "COPY", so the file bytes differ but supplier, number, date and gross total are the same.
    - **Suspected duplicate (0032):** reuses 0008's supplier and number, with a different date and amounts.
    - Duplicate detection only looks at *earlier* documents, as it would for stored invoices.
- **`expected_issues[].field`** names the primary affected field (for example `line_items[3].net_amount`, `customer`). T17 should match issues mainly on `rule_id`. T11 may report a field more precisely.
- **`tests/invoices/reference_rules.py`:** a small reference implementation of the rule semantics. It is used only by the dataset tests and is a starting point for T11.
- **Docker:** the dev stage copies `scripts/` and `datasets/`, and `.dockerignore` lets `scripts/invoice_generator/` through. The runtime stage still copies only `src/`.

## Completion report
- **Status:** done-pending-push. Everything is verified locally. The remote CI run is pending, because it needs an approved push and a PR.
- **Changed files:**
  - **Domain:** `src/findora/invoices/{__init__,models,rules,identifiers,company}.py`
  - **Generator:** `scripts/__init__.py`, `scripts/invoice_generator/{__init__,__main__,data,layout,dataset}.py`
  - **Dataset:** `datasets/invoices/v1/`: 32 PDFs, 32 gold JSON files and `manifest.json`
  - **Tests:** `tests/invoices/{__init__,test_models,test_identifiers,test_rules,test_dataset_v1,reference_rules}.py`, `tests/test_invoice_generator.py`
  - **Dependencies:** `pyproject.toml`, `uv.lock`
  - **Build:** `Dockerfile`, `.dockerignore`, `.gitattributes`
  - **Docs:** `CLAUDE.md`, `README.md`, `ROADMAP.md`, this spec
- **Key code paths:**
  - `scripts/invoice_generator/dataset.py::build_documents` (the clean invoices and the 12 seeders) and `write_dataset` (files and manifest)
  - `layout.py::render_invoice`
  - `findora.invoices.identifiers`
- **Decisions:**
  - The domain package gained `identifiers.py` and `company.py`, because the generator and T11 share them.
  - The `99xxxxxx` bank codes are clearly fictional.
  - The missing-field seed is the delivery date.
  - Duplicates are checked only against earlier documents.
  - The dev image copies `scripts/` and `datasets/`. The runtime image is unchanged.
- **Quality gates:** ruff check ✔ · ruff format ✔ · pytest 458 passed, 7 skipped (DB tests on the host, because `FINDORA_TEST_DATABASE_URL` is not set).
  - **Docker, isolated project `findora-t07`, dev image against PostgreSQL:** 456 passed, 9 skipped. All 9 are git-fingerprint tests, because the slim image has no git. No database tests were skipped.
  - **Runtime image:** checked to contain neither `faker` nor `reportlab`.
- **Code review: APPROVE**, with 2 minor findings and 1 nit. All three were fixed, and the work-tree fingerprint was unchanged.
  1. Some e-mail domains contained umlauts. They are now folded to ASCII (`muehle.example`), the dataset was regenerated, and the e-mail test also asserts ASCII.
  2. Nothing protected the dataset from line-ending conversion. `.gitattributes` now has `datasets/** -text`.
  3. A hard-coded `0.19` is replaced by `EXPECTED_VAT_RATE / 100`.
- **QA: PASS** on AC1–AC8, and the fingerprint was unchanged. QA checked AC1 from files, because its tools can't build images. The implementer checked the runtime image (see above). The review part of AC8 is confirmed by the resolutions above.
- **Open issues and skipped checks:**
  - **Remote CI** has not run yet.
  - ~~Leftover volume~~ **Resolved 2026-12-10:** with the owner's approval, `findora-t07_pgdata` was removed with `docker volume rm`. The development volumes `findora_pgdata` and `findora_documents` were checked before and after and are unchanged.
  - **Faker `de_DE` addresses** sometimes use Austrian-style house numbers such as `99/40`. That is acceptable for synthetic data.
