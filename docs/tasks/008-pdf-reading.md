# T08: PDF reading (pdfplumber compared with pypdf, ADR-0006)

- **Status:** planned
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
| `tests/reading/` | New |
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

## Completion report
