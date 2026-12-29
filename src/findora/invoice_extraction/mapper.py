"""Deterministic mapping from the LLM-facing schema to the domain `Invoice`.

The owner requires (2026-12-10) that the mapper distinguishes missing values
from invalid values and loses no information silently:

- **Missing:** the model returned `""` (or only whitespace), meaning "not on
  the document". The field becomes `None` and its path is listed in
  `missing_fields`.
- **Invalid:** the model returned a value that does not have the requested
  format, for example `"1.404,84"` for an amount or `"02/03/2026"` for a date.
  The field becomes `None` in the `Invoice`, and the original string is kept in
  `invalid_values` with the reason. Nothing is guessed: ambiguous formats are
  never "repaired".

Only lossless normalisations are applied: surrounding whitespace is stripped,
and spaces inside an IBAN are removed (the domain model stores IBANs without
spaces). The raw model output is kept separately for traceability (R11).

Field paths are dotted paths into `Invoice`, as in `rules.REQUIRED_FIELDS`, with
0-based list indexes: `line_items[2].unit_price`.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from findora.invoice_extraction.schema import (
    ExtractedBankDetails,
    ExtractedInvoice,
    ExtractedLineItem,
    ExtractedParty,
)
from findora.invoices.identifiers import normalise_iban
from findora.invoices.models import BankDetails, Invoice, LineItem, Party

# Exactly the format the schema asks for: optional minus, digits, optional
# dot and digits, ASCII only. No thousands separators, exponents, plus
# signs or symbols.
_PLAIN_DECIMAL = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

INVALID_DECIMAL = "not a plain decimal number (expected a format such as 1404.84)"
INVALID_DATE_FORMAT = "not a date in YYYY-MM-DD format"
INVALID_CALENDAR_DATE = "not a valid calendar date"


@dataclass(frozen=True)
class InvalidValue:
    """A value the model returned that does not have the requested format."""

    field: str
    value: str
    reason: str


@dataclass(frozen=True)
class MappedInvoice:
    invoice: Invoice
    missing_fields: tuple[str, ...]
    invalid_values: tuple[InvalidValue, ...]


class _Mapper:
    def __init__(self) -> None:
        self.missing: list[str] = []
        self.invalid: list[InvalidValue] = []

    def text(self, path: str, raw: str) -> str | None:
        value = raw.strip()
        if not value:
            self.missing.append(path)
            return None
        return value

    def decimal(self, path: str, raw: str) -> Decimal | None:
        value = self.text(path, raw)
        if value is None:
            return None
        if not _PLAIN_DECIMAL.fullmatch(value):
            self.invalid.append(InvalidValue(path, raw, INVALID_DECIMAL))
            return None
        return Decimal(value)

    def date(self, path: str, raw: str) -> date | None:
        value = self.text(path, raw)
        if value is None:
            return None
        if not _ISO_DATE.fullmatch(value):
            self.invalid.append(InvalidValue(path, raw, INVALID_DATE_FORMAT))
            return None
        try:
            return date.fromisoformat(value)
        except ValueError:
            self.invalid.append(InvalidValue(path, raw, INVALID_CALENDAR_DATE))
            return None

    def iban(self, path: str, raw: str) -> str | None:
        value = self.text(path, raw)
        return None if value is None else normalise_iban(value)

    def party(self, path: str, party: ExtractedParty) -> Party:
        return Party(
            name=self.text(f"{path}.name", party.name),
            street=self.text(f"{path}.street", party.street),
            postal_code=self.text(f"{path}.postal_code", party.postal_code),
            city=self.text(f"{path}.city", party.city),
            country_code=self.text(f"{path}.country_code", party.country_code),
            vat_id=self.text(f"{path}.vat_id", party.vat_id),
        )

    def bank(self, path: str, bank: ExtractedBankDetails) -> BankDetails:
        return BankDetails(
            iban=self.iban(f"{path}.iban", bank.iban),
            bic=self.text(f"{path}.bic", bank.bic),
            bank_name=self.text(f"{path}.bank_name", bank.bank_name),
        )

    def line_item(self, path: str, item: ExtractedLineItem) -> LineItem:
        return LineItem(
            description=self.text(f"{path}.description", item.description),
            quantity=self.decimal(f"{path}.quantity", item.quantity),
            unit_price=self.decimal(f"{path}.unit_price", item.unit_price),
            vat_rate=self.decimal(f"{path}.vat_rate", item.vat_rate),
            net_amount=self.decimal(f"{path}.net_amount", item.net_amount),
        )


def map_extracted_invoice(extracted: ExtractedInvoice) -> MappedInvoice:
    """Convert the model's string-only output into the domain `Invoice`."""
    m = _Mapper()
    if not extracted.line_items:
        m.missing.append("line_items")
    invoice = Invoice(
        invoice_number=m.text("invoice_number", extracted.invoice_number),
        issue_date=m.date("issue_date", extracted.issue_date),
        delivery_date=m.date("delivery_date", extracted.delivery_date),
        due_date=m.date("due_date", extracted.due_date),
        currency=m.text("currency", extracted.currency),
        supplier=m.party("supplier", extracted.supplier),
        customer=m.party("customer", extracted.customer),
        bank=m.bank("bank", extracted.bank),
        line_items=[
            m.line_item(f"line_items[{i}]", item)
            for i, item in enumerate(extracted.line_items)
        ],
        net_total=m.decimal("net_total", extracted.net_total),
        vat_total=m.decimal("vat_total", extracted.vat_total),
        gross_total=m.decimal("gross_total", extracted.gross_total),
    )
    return MappedInvoice(
        invoice=invoice,
        missing_fields=tuple(m.missing),
        invalid_values=tuple(m.invalid),
    )
