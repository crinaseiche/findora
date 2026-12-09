"""The invoice data model (product vision R3).

This is the single source of truth for invoice fields. The gold dataset (T07),
the extraction output (T09) and validation (T11) all use these models.

- Amounts are `Decimal`, never `float`. In JSON they serialise as strings, so no
  binary rounding enters stored or gold data.
- Every field is optional: `None` means "not on the document". The same model
  therefore describes complete invoices, incomplete extractions and invoices
  with a deliberately missing field.
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class _InvoiceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Party(_InvoiceModel):
    """A supplier or customer, with a structured address."""

    name: str | None = None
    street: str | None = None
    postal_code: str | None = None
    city: str | None = None
    country_code: str | None = Field(
        default=None, description="ISO 3166-1 alpha-2, for example DE"
    )
    vat_id: str | None = None


class BankDetails(_InvoiceModel):
    """The supplier's bank account for payment."""

    iban: str | None = Field(default=None, description="Without spaces")
    bic: str | None = None
    bank_name: str | None = None


class LineItem(_InvoiceModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    vat_rate: Decimal | None = Field(default=None, description="Percent, e.g. 19")
    net_amount: Decimal | None = None


class Invoice(_InvoiceModel):
    invoice_number: str | None = None
    issue_date: date | None = None
    delivery_date: date | None = Field(
        default=None, description="Date of supply (required on German invoices)"
    )
    due_date: date | None = None
    currency: str | None = Field(default=None, description="ISO 4217, e.g. EUR")
    supplier: Party = Field(default_factory=Party)
    customer: Party = Field(default_factory=Party)
    bank: BankDetails = Field(default_factory=BankDetails)
    line_items: list[LineItem] = Field(default_factory=list)
    net_total: Decimal | None = None
    vat_total: Decimal | None = None
    gross_total: Decimal | None = None
