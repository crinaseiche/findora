"""A minimal reference implementation of the v1 rules, for checking the dataset.

It exists so the T07 tests can prove that clean invoices break no rule and that
each seeded invoice breaks exactly its labelled rule. T11 implements the real
validation; these semantics are its reference.
"""

from decimal import Decimal

from findora.invoices.company import NORDVALE
from findora.invoices.identifiers import is_valid_de_vat_id, is_valid_iban
from findora.invoices.models import Invoice
from findora.invoices.rules import (
    AMOUNT_TOLERANCE,
    EXPECTED_VAT_RATE,
    REQUIRED_FIELDS,
    RuleId,
)


def _get(invoice: Invoice, dotted_path: str) -> object:
    value: object = invoice
    for part in dotted_path.split("."):
        value = getattr(value, part)
    return value


def _differs(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) > AMOUNT_TOLERANCE


def violated_rules(invoice: Invoice, earlier: list[Invoice]) -> set[RuleId]:
    """Rules this invoice breaks, given the invoices received before it."""
    rules: set[RuleId] = set()

    if (
        any(_get(invoice, path) is None for path in REQUIRED_FIELDS)
        or not invoice.line_items
    ):
        rules.add(RuleId.REQUIRED_FIELD_MISSING)

    for item in invoice.line_items:
        quantity, unit_price, net_amount = (
            item.quantity,
            item.unit_price,
            item.net_amount,
        )
        if (
            quantity is not None
            and unit_price is not None
            and net_amount is not None
            and _differs(quantity * unit_price, net_amount)
        ):
            rules.add(RuleId.LINE_NET_MISMATCH)
        if item.vat_rate is not None and item.vat_rate != EXPECTED_VAT_RATE:
            rules.add(RuleId.VAT_RATE_UNEXPECTED)

    net, vat, gross = invoice.net_total, invoice.vat_total, invoice.gross_total
    line_sum = sum(
        (item.net_amount or Decimal(0) for item in invoice.line_items), Decimal(0)
    )
    if net is not None and _differs(line_sum, net):
        rules.add(RuleId.NET_TOTAL_MISMATCH)
    rates = {item.vat_rate for item in invoice.line_items}
    rate = rates.pop() if len(rates) == 1 else None
    if (
        net is not None
        and vat is not None
        and rate is not None
        and _differs(net * rate / 100, vat)
    ):
        rules.add(RuleId.VAT_TOTAL_MISMATCH)
    if (
        net is not None
        and vat is not None
        and gross is not None
        and _differs(net + vat, gross)
    ):
        rules.add(RuleId.GROSS_TOTAL_MISMATCH)

    if (
        invoice.issue_date
        and invoice.due_date
        and invoice.due_date < invoice.issue_date
    ):
        rules.add(RuleId.DUE_DATE_BEFORE_ISSUE_DATE)
    if invoice.bank.iban is not None and not is_valid_iban(invoice.bank.iban):
        rules.add(RuleId.IBAN_INVALID)
    if (invoice.customer.name, invoice.customer.vat_id) != (
        NORDVALE.name,
        NORDVALE.vat_id,
    ):
        rules.add(RuleId.CUSTOMER_MISMATCH)
    for vat_id in (invoice.supplier.vat_id, invoice.customer.vat_id):
        if vat_id is not None and not is_valid_de_vat_id(vat_id):
            rules.add(RuleId.VAT_ID_INVALID)

    for other in earlier:
        same_number = (other.supplier.vat_id, other.invoice_number) == (
            invoice.supplier.vat_id,
            invoice.invoice_number,
        )
        if not same_number:
            continue
        if (other.issue_date, other.gross_total) == (
            invoice.issue_date,
            invoice.gross_total,
        ):
            rules.add(RuleId.DUPLICATE_INVOICE_CONFIRMED)
        else:
            rules.add(RuleId.DUPLICATE_INVOICE_SUSPECTED)
    return rules
