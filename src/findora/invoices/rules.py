"""The validation rule catalogue (product vision R5, R6).

T07 defines the rule IDs so error-seeded gold invoices can be labelled with
the issues they should trigger. T11 implements the rules themselves.

Severities:
- `error` (critical) blocks approval.
- `warning` can be overridden by the reviewer, with a mandatory reason.

The owner confirmed the duplicate severities on 2026-12-09; the others become
final when T11 is accepted.
"""

from decimal import Decimal
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class RuleId(StrEnum):
    LINE_NET_MISMATCH = "line_net_mismatch"
    NET_TOTAL_MISMATCH = "net_total_mismatch"
    VAT_TOTAL_MISMATCH = "vat_total_mismatch"
    GROSS_TOTAL_MISMATCH = "gross_total_mismatch"
    REQUIRED_FIELD_MISSING = "required_field_missing"
    DUE_DATE_BEFORE_ISSUE_DATE = "due_date_before_issue_date"
    IBAN_INVALID = "iban_invalid"
    CUSTOMER_MISMATCH = "customer_mismatch"
    VAT_ID_INVALID = "vat_id_invalid"
    VAT_RATE_UNEXPECTED = "vat_rate_unexpected"
    DUPLICATE_INVOICE_CONFIRMED = "duplicate_invoice_confirmed"
    DUPLICATE_INVOICE_SUSPECTED = "duplicate_invoice_suspected"


RULE_SEVERITIES: dict[RuleId, Severity] = {
    RuleId.LINE_NET_MISMATCH: Severity.ERROR,
    RuleId.NET_TOTAL_MISMATCH: Severity.ERROR,
    RuleId.VAT_TOTAL_MISMATCH: Severity.ERROR,
    RuleId.GROSS_TOTAL_MISMATCH: Severity.ERROR,
    RuleId.REQUIRED_FIELD_MISSING: Severity.ERROR,
    RuleId.DUE_DATE_BEFORE_ISSUE_DATE: Severity.ERROR,
    RuleId.IBAN_INVALID: Severity.ERROR,
    RuleId.CUSTOMER_MISMATCH: Severity.ERROR,
    RuleId.VAT_ID_INVALID: Severity.WARNING,
    RuleId.VAT_RATE_UNEXPECTED: Severity.WARNING,
    # A confirmed duplicate risks a double payment, so it blocks approval.
    RuleId.DUPLICATE_INVOICE_CONFIRMED: Severity.ERROR,
    RuleId.DUPLICATE_INVOICE_SUSPECTED: Severity.WARNING,
}

# Fields that must be present on every invoice (dotted paths into `Invoice`).
REQUIRED_FIELDS: tuple[str, ...] = (
    "invoice_number",
    "issue_date",
    "delivery_date",
    "due_date",
    "currency",
    "supplier.name",
    "supplier.vat_id",
    "customer.name",
    "bank.iban",
    "net_total",
    "vat_total",
    "gross_total",
)

# Domestic v1 scenario: the standard German VAT rate, in percent.
EXPECTED_VAT_RATE = Decimal(19)

# Amounts may differ by at most one cent, for rounding.
AMOUNT_TOLERANCE = Decimal("0.01")
