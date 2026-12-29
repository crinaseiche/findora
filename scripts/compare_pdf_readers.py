"""Compare PDF text extraction libraries on gold dataset v1 (T08, ADR-0006).

Run: `uv run python -m scripts.compare_pdf_readers [--limit N]`

Deterministic and free: no LLM is involved. For each reader variant it reports:
- value recall: the share of gold values (formatted as printed) found in the text
- line-item integrity: the share of line items whose description, quantity,
  unit price and amount appear together on one text line
- column separation: the share of left-column values (customer name, street,
  postal code and city) that are followed by a gap of 2+ spaces or the line end,
  so they cannot run into the right-hand invoice details
- the average text length, a proxy for LLM input tokens
- the median reading time per document
"""

import argparse
import io
import json
import re
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pdfplumber
import pypdf

from findora.invoices.models import Invoice
from findora.reading.reader import squeeze_layout_text
from scripts.invoice_generator.layout import (
    format_amount,
    format_date,
    format_iban,
    format_quantity,
)

DATASET_DIR = Path(__file__).resolve().parents[1] / "datasets" / "invoices" / "v1"
TIMING_REPEATS = 3


def _pypdf_default(data: bytes) -> str:
    return pypdf.PdfReader(io.BytesIO(data)).pages[0].extract_text()


def _pypdf_layout(data: bytes) -> str:
    return (
        pypdf.PdfReader(io.BytesIO(data))
        .pages[0]
        .extract_text(extraction_mode="layout")
    )


def _pdfplumber_default(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return pdf.pages[0].extract_text() or ""


def _pdfplumber_layout(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return pdf.pages[0].extract_text(layout=True) or ""


def _pypdf_layout_squeezed(data: bytes) -> str:
    return squeeze_layout_text(_pypdf_layout(data))


READERS: dict[str, Callable[[bytes], str]] = {
    f"pypdf {pypdf.__version__}": _pypdf_default,
    f"pypdf {pypdf.__version__} (layout)": _pypdf_layout,
    f"pypdf {pypdf.__version__} (layout, squeezed)": _pypdf_layout_squeezed,
    f"pdfplumber {pdfplumber.__version__}": _pdfplumber_default,
    f"pdfplumber {pdfplumber.__version__} (layout)": _pdfplumber_layout,
}


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def printed_values(invoice: Invoice) -> list[str]:
    """Gold values as the layout prints them."""
    values: list[str | None] = [invoice.invoice_number, invoice.currency]
    for value in (invoice.issue_date, invoice.delivery_date, invoice.due_date):
        values.append(format_date(value) if value else None)
    for amount in (invoice.net_total, invoice.vat_total, invoice.gross_total):
        values.append(format_amount(amount) if amount is not None else None)
    for party in (invoice.supplier, invoice.customer):
        values += [
            party.name,
            party.street,
            party.postal_code,
            party.city,
            party.vat_id,
        ]
    bank = invoice.bank
    values += [format_iban(bank.iban) if bank.iban else None, bank.bic, bank.bank_name]
    for item in invoice.line_items:
        values.append(item.description)
        if item.unit_price is not None:
            values.append(format_amount(item.unit_price))
        if item.net_amount is not None:
            values.append(format_amount(item.net_amount))
    return [value for value in values if value]


def line_item_rows(invoice: Invoice) -> list[list[str]]:
    rows = []
    for item in invoice.line_items:
        assert item.quantity is not None and item.unit_price is not None
        assert item.net_amount is not None and item.description is not None
        rows.append(
            [
                item.description,
                format_quantity(item.quantity),
                format_amount(item.unit_price),
                format_amount(item.net_amount),
            ]
        )
    return rows


def left_column_values(invoice: Invoice) -> list[str]:
    """Customer block values printed beside the invoice details column."""
    customer = invoice.customer
    city_line = f"{customer.postal_code or ''} {customer.city or ''}".strip()
    return [value for value in (customer.name, customer.street, city_line) if value]


@dataclass
class ReaderResult:
    reader: str
    documents: int
    values_found: int
    values_total: int
    rows_intact: int
    rows_total: int
    columns_separated: int
    columns_total: int
    total_chars: int
    median_ms: float

    @property
    def value_recall(self) -> float:
        return self.values_found / self.values_total

    @property
    def line_item_integrity(self) -> float:
        return self.rows_intact / self.rows_total

    @property
    def column_separation(self) -> float:
        return self.columns_separated / self.columns_total

    @property
    def average_chars(self) -> float:
        return self.total_chars / self.documents


def load_documents(limit: int | None = None) -> list[tuple[bytes, Invoice]]:
    manifest: dict[str, Any] = json.loads((DATASET_DIR / "manifest.json").read_text())
    entries = (
        manifest["documents"][:limit] if limit is not None else manifest["documents"]
    )
    return [
        (
            (DATASET_DIR / entry["pdf"]).read_bytes(),
            Invoice.model_validate(
                json.loads((DATASET_DIR / entry["gold"]).read_text())["gold"]
            ),
        )
        for entry in entries
    ]


def evaluate(
    name: str, read: Callable[[bytes], str], documents: list[tuple[bytes, Invoice]]
) -> ReaderResult:
    result = ReaderResult(name, len(documents), 0, 0, 0, 0, 0, 0, 0, 0.0)
    timings: list[float] = []
    for data, invoice in documents:
        for _ in range(TIMING_REPEATS):
            started = time.perf_counter()
            text = read(data)
            timings.append((time.perf_counter() - started) * 1000)
        result.total_chars += len(text)
        flat = _normalise(text)
        values = printed_values(invoice)
        result.values_total += len(values)
        result.values_found += sum(_normalise(value) in flat for value in values)
        lines = [_normalise(line) for line in text.splitlines()]
        for row in line_item_rows(invoice):
            result.rows_total += 1
            result.rows_intact += any(
                all(cell in line for cell in row) for line in lines
            )
        for value in left_column_values(invoice):
            result.columns_total += 1
            gap = re.compile(re.escape(value) + r"( {2,}|$)")
            result.columns_separated += any(
                gap.search(line) for line in text.splitlines()
            )
    result.median_ms = statistics.median(timings)
    return result


def compare(limit: int | None = None) -> list[ReaderResult]:
    documents = load_documents(limit)
    return [evaluate(name, read, documents) for name, read in READERS.items()]


def markdown_table(results: list[ReaderResult]) -> str:
    header = (
        "| Reader | Documents | Value recall | Line-item integrity | Column separation "
        "| Average characters | Median time per document |"
    )
    lines = [header, "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(
            f"| {r.reader} | {r.documents} "
            f"| {r.value_recall:.1%} ({r.values_found}/{r.values_total}) "
            f"| {r.line_item_integrity:.1%} ({r.rows_intact}/{r.rows_total}) "
            f"| {r.column_separation:.1%} ({r.columns_separated}/{r.columns_total}) "
            f"| {r.average_chars:,.0f} "
            f"| {r.median_ms:.1f} ms |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--limit", type=int, default=None, help="Only the first N documents"
    )
    args = parser.parse_args()
    print(markdown_table(compare(args.limit)))


if __name__ == "__main__":
    main()
