"""The mapper keeps missing and invalid values apart and loses nothing."""

from datetime import date
from decimal import Decimal

import pytest

from findora.invoice_extraction.mapper import (
    INVALID_CALENDAR_DATE,
    INVALID_DATE_FORMAT,
    INVALID_DECIMAL,
    InvalidValue,
    map_extracted_invoice,
)
from findora.invoices.models import Invoice
from tests.invoice_extraction.helpers import extracted_from_gold, gold_record


@pytest.mark.parametrize("document_id", ["0001", "0004", "0015", "0020"])
def test_perfect_output_maps_to_the_gold_invoice(document_id: str) -> None:
    mapped = map_extracted_invoice(extracted_from_gold(document_id))

    assert mapped.invoice == Invoice.model_validate(gold_record(document_id)["gold"])
    assert mapped.missing_fields == ()
    assert mapped.invalid_values == ()


def test_empty_and_blank_strings_are_missing_not_invalid() -> None:
    extracted = extracted_from_gold("0001")
    extracted.delivery_date = ""
    extracted.supplier.vat_id = "   "
    extracted.line_items[1].unit_price = ""

    mapped = map_extracted_invoice(extracted)

    assert mapped.missing_fields == (
        "delivery_date",
        "supplier.vat_id",
        "line_items[1].unit_price",
    )
    assert mapped.invalid_values == ()
    assert mapped.invoice.delivery_date is None
    assert mapped.invoice.supplier.vat_id is None
    assert mapped.invoice.line_items[1].unit_price is None


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("1.618,27", INVALID_DECIMAL),  # German format: ambiguous, never repaired
        ("1,618.27", INVALID_DECIMAL),
        ("EUR 1618.27", INVALID_DECIMAL),
        ("1618.27 €", INVALID_DECIMAL),
        ("1.6e3", INVALID_DECIMAL),
        ("+1618.27", INVALID_DECIMAL),
        ("١٦١٨", INVALID_DECIMAL),  # non-ASCII digits
        ("n/a", INVALID_DECIMAL),
    ],
)
def test_badly_formatted_amount_is_invalid_and_kept_verbatim(
    value: str, reason: str
) -> None:
    extracted = extracted_from_gold("0001")
    extracted.gross_total = value

    mapped = map_extracted_invoice(extracted)

    assert mapped.invoice.gross_total is None
    assert mapped.invalid_values == (InvalidValue("gross_total", value, reason),)
    assert mapped.missing_fields == ()


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("10 Sep 2026", INVALID_DATE_FORMAT),
        ("10.09.2026", INVALID_DATE_FORMAT),
        ("20260910", INVALID_DATE_FORMAT),
        ("2026-02-30", INVALID_CALENDAR_DATE),
        ("2026-13-01", INVALID_CALENDAR_DATE),
    ],
)
def test_badly_formatted_date_is_invalid_and_kept_verbatim(
    value: str, reason: str
) -> None:
    extracted = extracted_from_gold("0001")
    extracted.due_date = value

    mapped = map_extracted_invoice(extracted)

    assert mapped.invoice.due_date is None
    assert mapped.invalid_values == (InvalidValue("due_date", value, reason),)


def test_line_item_paths_are_indexed() -> None:
    extracted = extracted_from_gold("0004")
    extracted.line_items[3].vat_rate = "19%"

    mapped = map_extracted_invoice(extracted)

    assert mapped.invalid_values == (
        InvalidValue("line_items[3].vat_rate", "19%", INVALID_DECIMAL),
    )
    assert mapped.invoice.line_items[3].vat_rate is None
    assert mapped.invoice.line_items[3].net_amount == Decimal("1404.84")


def test_no_line_items_is_reported_as_missing() -> None:
    extracted = extracted_from_gold("0001")
    extracted.line_items = []

    mapped = map_extracted_invoice(extracted)

    assert mapped.missing_fields == ("line_items",)
    assert mapped.invoice.line_items == []


def test_only_lossless_normalisation_is_applied() -> None:
    extracted = extracted_from_gold("0001")
    extracted.bank.iban = "de69 9901 0101 0922 1216 76"
    extracted.invoice_number = "  FKK-2026-00101 "
    extracted.issue_date = " 2026-09-10 "
    extracted.net_total = "-12.50"

    mapped = map_extracted_invoice(extracted)

    assert mapped.invoice.bank.iban == "DE69990101010922121676"
    assert mapped.invoice.invoice_number == "FKK-2026-00101"
    assert mapped.invoice.issue_date == date(2026, 9, 10)
    assert mapped.invoice.net_total == Decimal("-12.50")
    assert mapped.invalid_values == ()


def test_text_fields_are_not_reinterpreted() -> None:
    extracted = extracted_from_gold("0001")
    extracted.currency = "eur"
    extracted.supplier.country_code = "Germany"

    mapped = map_extracted_invoice(extracted)

    # Format checks of free-text fields belong to validation (T11).
    assert mapped.invoice.currency == "eur"
    assert mapped.invoice.supplier.country_code == "Germany"
