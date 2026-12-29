"""The invoice domain model (T07)."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from findora.invoices.models import Invoice, LineItem, Party


def test_amounts_survive_a_json_round_trip_exactly_as_strings() -> None:
    invoice = Invoice(
        net_total=Decimal("1359.89"),
        line_items=[LineItem(quantity=Decimal(3), unit_price=Decimal("0.10"))],
    )

    payload = invoice.model_dump(mode="json")
    restored = Invoice.model_validate_json(invoice.model_dump_json())

    assert payload["net_total"] == "1359.89"
    assert payload["line_items"][0]["unit_price"] == "0.10"
    assert restored == invoice
    assert restored.line_items[0].unit_price == Decimal("0.10")


def test_every_field_is_optional_so_missing_values_are_none() -> None:
    invoice = Invoice()

    assert invoice.invoice_number is None
    assert invoice.delivery_date is None
    assert invoice.supplier == Party()
    assert invoice.bank.iban is None
    assert invoice.line_items == []


def test_dates_are_parsed_from_iso_strings() -> None:
    invoice = Invoice.model_validate({"issue_date": "2026-09-10"})

    assert invoice.issue_date == date(2026, 9, 10)


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Invoice.model_validate({"invoice_no": "X-1"})
