"""Scoring rules: normalisation, outcomes, line items and summaries."""

from decimal import Decimal

from findora.evals.metrics import (
    Outcome,
    score_document,
    summarise,
    summarise_by_field,
)
from findora.invoices.models import BankDetails, Invoice, LineItem, Party


def _outcomes(gold: Invoice, extracted: Invoice) -> dict[str, Outcome]:
    return {s.path: s.outcome for s in score_document(gold, extracted).fields}


def test_normalisation_ignores_case_whitespace_and_decimal_scale() -> None:
    gold = Invoice(
        supplier=Party(name="Flantz  Kroker KGaA"),
        bank=BankDetails(iban="DE69990101010922121676"),
        net_total=Decimal("10.50"),
    )
    extracted = Invoice(
        supplier=Party(name="flantz kroker KGAA"),
        bank=BankDetails(iban="de69 9901 0101 0922 1216 76"),
        net_total=Decimal("10.5"),
    )
    assert score_document(gold, extracted).exact_match


def test_each_outcome() -> None:
    gold = Invoice(invoice_number="A-1", currency="EUR", net_total=Decimal(10))
    extracted = Invoice(invoice_number="A-1", currency="USD", vat_total=Decimal(2))
    outcomes = _outcomes(gold, extracted)
    assert outcomes["invoice_number"] is Outcome.CORRECT
    assert outcomes["currency"] is Outcome.WRONG
    assert outcomes["net_total"] is Outcome.MISSING
    assert outcomes["vat_total"] is Outcome.HALLUCINATED
    assert outcomes["gross_total"] is Outcome.CORRECT_ABSENT


def test_summary_separates_accuracy_completeness_and_hallucination() -> None:
    gold = Invoice(invoice_number="A-1", currency="EUR", net_total=Decimal(10))
    extracted = Invoice(invoice_number="A-1", currency="USD", vat_total=Decimal(2))
    summary = summarise(score_document(gold, extracted).fields)
    assert (summary.gold_values, summary.correct) == (3, 1)
    assert summary.accuracy == 1 / 3
    assert summary.completeness == 2 / 3
    assert summary.hallucinated == 1
    # 23 single fields, 3 of them with a gold value.
    assert summary.absent_in_gold == 20


def test_missing_and_extra_lines() -> None:
    line = LineItem(description="Pallet", quantity=Decimal(2))
    one, two = Invoice(line_items=[line]), Invoice(line_items=[line, line])

    short = score_document(two, one)
    assert not short.exact_match
    assert [e.path for e in short.errors] == [
        "line_items[1].description",
        "line_items[1].quantity",
    ]
    assert {e.outcome for e in short.errors} == {Outcome.MISSING}

    long = score_document(one, two)
    assert {e.outcome for e in long.errors} == {Outcome.HALLUCINATED}


def test_an_extra_empty_line_is_not_an_exact_match() -> None:
    score = score_document(Invoice(), Invoice(line_items=[LineItem()]))
    assert score.errors == ()
    assert not score.exact_match


def test_summary_by_field_groups_lines_and_lists_every_field() -> None:
    gold = Invoice(
        line_items=[LineItem(quantity=Decimal(1)), LineItem(quantity=Decimal(2))]
    )
    extracted = Invoice(
        line_items=[LineItem(quantity=Decimal(1)), LineItem(quantity=Decimal(3))]
    )
    summary = summarise_by_field([score_document(gold, extracted)])
    assert len(summary) == 23 + 5
    assert summary["line_items[].quantity"].accuracy == 0.5
    assert summary["net_total"].accuracy is None


def test_a_failed_extraction_scores_zero() -> None:
    gold = Invoice(invoice_number="A-1", line_items=[LineItem(description="Pallet")])
    summary = summarise(score_document(gold, Invoice()).fields)
    assert summary.accuracy == 0
    assert summary.completeness == 0


def test_a_value_in_an_unusable_format_is_missing_or_hallucinated() -> None:
    raw = "02/03/2026"
    absent = score_document(Invoice(), Invoice(), {"delivery_date": raw})
    (error,) = absent.errors
    assert error.outcome is Outcome.HALLUCINATED
    assert error.extracted is not None and raw in error.extracted

    gold = Invoice(net_total=Decimal(10))
    (error,) = score_document(gold, Invoice(), {"net_total": "10,00"}).errors
    assert error.outcome is Outcome.MISSING
    assert error.extracted is not None and "10,00" in error.extracted
