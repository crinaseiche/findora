"""The LLM-facing extraction schema.

It mirrors the domain `Invoice` (R3) field by field, with two deliberate
differences (owner decision, 2026-12-10):

- **Every field is a required string.** `""` means "not on the document".
  Anthropic structured outputs allow at most 24 optional and 16 union-typed
  (nullable) properties per request; the domain model has about 30 nullable
  fields, so it cannot be sent as is.
- **Amounts and dates are strings** in a fixed format. The deterministic mapper
  (`mapper.py`) converts them to `Decimal` and `date`, and reports values it
  cannot convert instead of dropping them.

The `Field` descriptions are sent to the model, so they are part of the prompt:
changing one changes extraction behaviour and must bump `PROMPT_VERSION`.
"""

from pydantic import BaseModel, ConfigDict, Field

_EMPTY = ' Empty string "" if it is not on the document.'
_AMOUNT = (
    "Plain decimal number with a dot as the decimal separator, no thousands "
    "separators, no currency symbol, for example 1404.84."
)
_DATE = "Date as YYYY-MM-DD."


class _ExtractedModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedParty(_ExtractedModel):
    name: str = Field(description="Legal name of the company." + _EMPTY)
    street: str = Field(description="Street and house number." + _EMPTY)
    postal_code: str = Field(description="Postal code." + _EMPTY)
    city: str = Field(description="City." + _EMPTY)
    country_code: str = Field(
        description="ISO 3166-1 alpha-2 country code, for example DE." + _EMPTY
    )
    vat_id: str = Field(
        description="VAT identification number, for example DE123456789." + _EMPTY
    )


class ExtractedBankDetails(_ExtractedModel):
    iban: str = Field(description="The supplier's IBAN, without spaces." + _EMPTY)
    bic: str = Field(description="BIC (SWIFT code)." + _EMPTY)
    bank_name: str = Field(description="Name of the bank." + _EMPTY)


class ExtractedLineItem(_ExtractedModel):
    description: str = Field(description="Item description as printed." + _EMPTY)
    quantity: str = Field(description="Quantity. " + _AMOUNT + _EMPTY)
    unit_price: str = Field(description="Net unit price. " + _AMOUNT + _EMPTY)
    vat_rate: str = Field(
        description="VAT rate in percent, without the % sign, for example 19." + _EMPTY
    )
    net_amount: str = Field(description="Net line amount. " + _AMOUNT + _EMPTY)


class ExtractedInvoice(_ExtractedModel):
    invoice_number: str = Field(description="The invoice number." + _EMPTY)
    issue_date: str = Field(description="Invoice (issue) date. " + _DATE + _EMPTY)
    delivery_date: str = Field(
        description="Delivery date (date of supply). " + _DATE + _EMPTY
    )
    due_date: str = Field(description="Payment due date. " + _DATE + _EMPTY)
    currency: str = Field(
        description="ISO 4217 currency code, for example EUR." + _EMPTY
    )
    supplier: ExtractedParty = Field(description="The company that issued the invoice.")
    customer: ExtractedParty = Field(description="The billed company (bill to).")
    bank: ExtractedBankDetails = Field(
        description="The supplier's bank account for payment."
    )
    line_items: list[ExtractedLineItem] = Field(
        description="One entry per invoice line, in document order."
    )
    net_total: str = Field(description="Total net amount. " + _AMOUNT + _EMPTY)
    vat_total: str = Field(description="Total VAT amount. " + _AMOUNT + _EMPTY)
    gross_total: str = Field(
        description="Total amount due, including VAT. " + _AMOUNT + _EMPTY
    )
