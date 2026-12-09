# T08: PDF reading (pdfplumber compared with pypdf, ADR-0006)

- **Status:** done-pending-push
- **Batch:** 2
- **Related ADRs:** 0006 (new, written in this task)
- **Product requirements:** [R1, R4](../PRODUCT_VISION.md)

## Problem

The "Read" step of the pipeline does not exist. The LLM needs the invoice's text, and that text must keep the layout well enough that line items stay on one line and labels stay next to their values. Both pypdf (already a runtime dependency, not yet used in code) and pdfplumber are candidates. The choice should come from measurement, not opinion.

## Approach and why

**1. A small reading interface.** `src/findora/reading/`:
- `read_pdf(data: bytes) -> ReadDocument`, where `ReadDocument` holds `text`, `page_count`, `reader` (its name and version) and `elapsed_ms`.
- **Domain errors:**

  | Error | Cause |
  |---|---|
  | `NotAPdfError` | the file is not a PDF |
  | `EncryptedPdfError` | the PDF is encrypted |
  | `TooManyPagesError` | more than one page (single-page v1, R1) |
  | `NoTextLayerError` | blank or scanned PDF, out of scope until T26 |

- Deterministic, with no LLM. The checks run before any paid call, so a bad upload never costs money.

**2. A measured comparison.** `scripts/compare_pdf_readers.py` runs both libraries over all 32 dataset v1 PDFs. It reports these metrics:
- **Value recall:** the share of gold values that appear in the extracted text after normalising whitespace. This includes amounts formatted as printed, the IBAN and the VAT IDs. It is a free proxy for "the LLM can find it".
- **Line-item integrity:** the share of line items whose description, quantity and amount appear on the same text line.
- **Reading time** per document.

The results table goes into **ADR-0006**. The library that wins becomes the reader.

**3. Keep one library.**
- If pdfplumber wins, it is added and pypdf is removed, including from T07's integrity test, which then uses the reader.
- If pypdf wins, nothing is added.
- Either way, two parsers that do the same job are not kept.

## Files and components affected

| File | Change |
|---|---|
| `pyproject.toml`, `uv.lock` | `pdfplumber` added for the comparison. Afterwards only the winning library stays a runtime dependency |
| `src/findora/reading/{__init__,reader,errors}.py` | New |
| `scripts/compare_pdf_readers.py` | New: comparison script |
| `docs/adr/0006-pdf-reader.md`, `docs/adr/README.md` | New ADR with the measured results |
| `tests/reading/`, `tests/test_compare_pdf_readers.py` | New |
| `.dockerignore` | *(Added during implementation)* The dev image also includes `scripts/compare_pdf_readers.py`, so the comparison test runs in the containerised suite |
| `README.md` | Architecture and the ADR table |
| `CLAUDE.md` | Architecture: the reading package |

## New concepts

- **Text layer and layout-aware extraction:** a digital PDF stores positioned glyphs, not lines. pdfplumber groups characters into lines using their coordinates. pypdf follows the content stream order. This difference shows on tables.
- **Measuring before choosing:** a small benchmark, recorded in an ADR, replaces a choice based on taste.

## Testing strategy

- **Reader on the dataset:** for every invoice in dataset v1, the text contains the invoice number, both VAT IDs, the IBAN and the gross total, and `page_count == 1`.
- **Errors:** each error is raised for a fixture:
  - non-PDF bytes
  - an encrypted PDF
  - a two-page PDF
  - a blank page with no text

  These small fixtures are generated in the tests with ReportLab, which is a dev dependency.
- **The comparison script** runs in a test on 2 documents and produces the expected table columns.
- **No network or LLM calls.**

## Acceptance criteria

1. ADR-0006 records both libraries' value recall, line-item integrity and reading time on dataset v1, and the decision follows from them.
2. Exactly one PDF library remains a runtime dependency.
3. `read_pdf` returns text, page count, reader name and version, and elapsed time. On all 32 dataset PDFs, the key gold values appear in the text.
4. The four domain errors are raised for their fixtures, and none of them causes an LLM call.
5. The legacy endpoint, the OpenAPI snapshot and the characterization tests are unchanged.
6. Ruff and pytest pass. Review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

OCR and scanned PDFs (T26). Multi-page invoices (T23). The upload endpoint and file storage (T13).

## Escalation points

- `pdfplumber` does not install on Python 3.14.
- Neither library reaches 100% value recall on dataset v1. That would mean the dataset layout or the reading approach needs a decision.

## Implementation notes

**Measurement and decision (ADR-0006).** The comparison measured five variants on all 32 invoices:
- pypdf, default and layout mode
- pdfplumber, default and layout mode
- pypdf layout mode with the alignment padding squeezed.

**Two metrics beyond the spec**, because the first results made them necessary:
- **Column separation:** pdfplumber's default mode merges side-by-side columns into one line. Value recall and row integrity cannot see this.
- **Average characters:** layout modes multiply the text length, which costs input tokens.

**Results:**
- Only pypdf layout with squeezing scores 100% on value recall, line-item integrity and column separation.
- Its text is 910 characters on average, against 860 for the default modes.
- It reads a document in 4.5 ms, against about 20 ms for pdfplumber.

**Dependency deviation from the spec:**
- The spec says "if pypdf wins, nothing is added". pypdf did win, and it stays the only runtime PDF library (AC2).
- pdfplumber was kept in the **dev** group, not removed, so `scripts/compare_pdf_readers.py`, its test and the ADR comparison can be re-run when layouts change (T22).
- pdfplumber pulls in `pdfminer.six` and `pypdfium2`, both dev-only. `uv export --no-dev` lists only pypdf.

**Reader (`src/findora/reading/`):**
- **Checks, before any parsing:**
  - The `%PDF-` header is checked first.
  - `is_encrypted`, 0 pages and more than `MAX_PAGES` (1) are rejected.
  - Empty text after squeezing raises `NoTextLayerError`.
- **Corrupt files:** pypdf errors, and the plain Python errors a damaged file can raise inside the parser (`ValueError`, `KeyError`, and others), become `NotAPdfError`.
- **No document text in messages or logs:** error messages never contain document text, and logs record only page count, length and time.
- **`squeeze_layout_text`:**
  - trailing spaces are removed
  - 3 or more spaces become 2
  - 2 or more blank lines become 1.
- **No LLM client:** a subprocess test proves that importing `findora.reading` loads no LangChain, Google or Anthropic modules.
- **Fixtures:** the error-case PDFs (two-page, blank, encrypted) are drawn with ReportLab in `tests/reading/conftest.py`. A truncated copy of a dataset PDF covers corrupt input.

## Completion report
- **Status:** done-pending-push. Everything is verified locally. The remote CI run is pending, because it needs an approved push and a PR.
- **Changed files:**
  - **Reader:** `src/findora/reading/{__init__,errors,reader}.py`
  - **Comparison script:** `scripts/compare_pdf_readers.py`
  - **ADR:** `docs/adr/0006-pdf-reader.md`, `docs/adr/README.md`
  - **Tests:** `tests/reading/{__init__,conftest,test_reader}.py`, `tests/test_compare_pdf_readers.py`
  - **Dependencies:** `pyproject.toml`, `uv.lock` (pdfplumber in the dev group)
  - **Build:** `.dockerignore`
  - **Docs:** `CLAUDE.md`, `README.md`, `ROADMAP.md`, this spec
- **Key code paths:**
  - `findora.reading.reader.read_pdf`: header check → pypdf → encrypted, page-count and empty-text checks → `squeeze_layout_text`
  - `scripts/compare_pdf_readers.py::compare`
- **Decisions:**
  - pypdf in layout mode, with the alignment padding squeezed (ADR-0006). It is the only variant at 100% on recall, line items and column separation, at about 910 characters per invoice.
  - Two metrics were added beyond the spec: column separation and average characters.
  - pdfplumber is kept as a **dev-only** dependency so the comparison can be re-run. **This needs the owner's acceptance** (see the open issues).
- **Quality gates:** ruff check ✔ · ruff format ✔ · pytest 507 passed, 7 skipped (DB tests on the host, because `FINDORA_TEST_DATABASE_URL` is not set).
  - **Docker, dev image against PostgreSQL:** 504 passed, 9 skipped (the git-fingerprint tests; no git in the slim image). This ran before the nit fixes, which added one test.
  - **Runtime image:** contains pypdf and none of pdfplumber, pdfminer, pypdfium2, faker or reportlab.
- **Code review: APPROVE**, with 1 minor finding and 2 nits. The work-tree fingerprint was unchanged.
  1. **pdfplumber kept in the dev group:** documented, and raised with the owner for acceptance (not changed).
  2. **Possible masked programming errors:** the parser failure now logs its exception type at debug level, never its message, and a test covers this.
  3. **`--limit 0`:** it now means zero documents (`is not None`).
- **QA: PASS** on AC1–AC6, and the fingerprint was unchanged. QA re-ran the full comparison, and every count matches the ADR. The review part of AC6 is confirmed by the resolutions above.
- **Open issues:**
  - **Owner decision:** keep pdfplumber, with pdfminer.six and pypdfium2, as dev-only dependencies for re-running the ADR-0006 comparison, or remove them and drop the comparison script and its test.
  - **Remote CI** has not run yet.
