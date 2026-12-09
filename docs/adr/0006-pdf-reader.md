# ADR-0006: pypdf in layout mode as the PDF reader

- **Status:** Accepted
- **Date:** 2026-12-10
- **Task:** T08

## Context

The "Read" step turns a digital, single-page invoice PDF into text for the LLM (product vision R1, R4). The text must contain every printed value. It must also keep the document's structure:
- each line item's values stay on one line, so the model can tell which quantity belongs to which description
- side-by-side columns stay apart, for example the customer address next to the invoice details.

Input tokens cost money, so the text should not be much longer than necessary.

**Candidates:**
- **pypdf:** already a runtime dependency, but not yet used in code.
- **pdfplumber:** builds on pdfminer.six and pypdfium2.

Each library was tried in its default mode and in its layout-preserving mode.

## Measurement

The test set is gold dataset v1: 32 invoices, 1,040 printed values and 123 line items. The script is `uv run python -m scripts.compare_pdf_readers`. It is deterministic and makes no LLM calls.

| Reader | Documents | Value recall | Line-item integrity | Column separation | Average characters | Median time per document |
|---|---|---|---|---|---|---|
| pypdf 7.1.1 | 32 | 100.0% (1040/1040) | 0.0% (0/123) | 100.0% (96/96) | 860 | 3.9 ms |
| pypdf 7.1.1 (layout) | 32 | 100.0% (1040/1040) | 100.0% (123/123) | 100.0% (96/96) | 2,189 | 4.5 ms |
| **pypdf 7.1.1 (layout, squeezed)** | 32 | 100.0% (1040/1040) | 100.0% (123/123) | 100.0% (96/96) | 910 | 4.5 ms |
| pdfplumber 0.11.11 | 32 | 100.0% (1040/1040) | 100.0% (123/123) | 0.0% (0/96) | 859 | 20.3 ms |
| pdfplumber 0.11.11 (layout) | 32 | 100.0% (1040/1040) | 100.0% (123/123) | 100.0% (96/96) | 5,312 | 21.0 ms |

**Metrics:**
- **Value recall:** gold values, formatted as printed, found in the text after normalising whitespace.
- **Line-item integrity:** a line item counts as intact if its description, quantity, unit price and amount are on one text line.
- **Column separation:** a left-column customer value counts as separated if it is followed by at least two spaces or by the end of the line.
- **Characters:** a proxy for input tokens.

**What the numbers show:**
- **pypdf's default mode** puts every text fragment on its own line. Columns therefore never merge, but every table row is broken apart.
- **pdfplumber's default mode** keeps rows intact, but it joins side-by-side columns with a single space. For example, `Nordvale Distribution GmbH Invoice date: 10 Sep 2026` becomes one ambiguous line.
- **Both layout modes** keep rows and columns. They pad lines with alignment spaces, 2.5× to 6× the characters.
- **Squeezing the padding:** runs of 3 or more spaces become a two-space column gap, and repeated blank lines become one. This keeps all three structural properties at almost the size of the default text: 910 characters on average, against 860.

## Decision

- **The PDF reader is pypdf in layout mode,** with the alignment padding squeezed (`findora.reading.read_pdf`).
- **pypdf stays the only PDF library in the runtime dependencies.**
- **pdfplumber stays a dev dependency,** only so this comparison can be re-run as layouts are added.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| pypdf default | Smallest text, fastest | Breaks every table row apart (0% line-item integrity) |
| pdfplumber default | Rows intact, compact | Merges side-by-side columns (0% column separation); about 5× slower; two extra runtime packages, one of them a native binary (pypdfium2) |
| pdfplumber layout | All structure kept | About 6× the characters, so more input tokens; slower; extra packages |
| **pypdf layout, squeezed** | All structure kept, near-minimal size, fastest of the structure-keeping options, already a dependency | Depends on pypdf's layout heuristics, which a future layout might confuse |

## Consequences

- No new runtime dependency is needed. `pdfplumber`, `pdfminer.six` and `pypdfium2` are in the dev group only.
- **The reader's name and version are recorded:** `ReadDocument.reader` and `reader_version`. T10 records them in every evaluation run, so a change of reader or library version can be seen in the results.
- **The result only holds for this dataset.** The measurement covers one generated layout, `standard-v1`. When T22 adds layouts, and T23 and T26 add multi-page and scanned documents, the comparison is run again, and this ADR may be superseded.
- Text extraction happens before any LLM call. The reader's errors for non-PDF, encrypted, multi-page and blank or scanned files reject a document without cost.
