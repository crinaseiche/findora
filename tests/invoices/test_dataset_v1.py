"""Integrity of the committed gold dataset v1 (T07)."""

import hashlib
import io
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader

from findora.invoices.company import NORDVALE
from findora.invoices.models import Invoice
from findora.invoices.rules import EXPECTED_VAT_RATE, RuleId
from tests.invoices.reference_rules import violated_rules

DATASET_DIR = Path(__file__).resolve().parents[2] / "datasets" / "invoices" / "v1"


def _manifest() -> dict[str, Any]:
    return json.loads((DATASET_DIR / "manifest.json").read_text(encoding="utf-8"))


def _gold_files() -> list[dict[str, Any]]:
    return [
        json.loads((DATASET_DIR / entry["gold"]).read_text(encoding="utf-8"))
        for entry in _manifest()["documents"]
    ]


def _invoice(gold_file: dict[str, Any]) -> Invoice:
    return Invoice.model_validate(gold_file["gold"])


def test_manifest_matches_the_files_on_disk() -> None:
    manifest = _manifest()
    listed = set()
    for entry in manifest["documents"]:
        for kind in ("pdf", "gold"):
            path = DATASET_DIR / entry[kind]
            assert (
                hashlib.sha256(path.read_bytes()).hexdigest() == entry[f"{kind}_sha256"]
            )
            listed.add(entry[kind])

    on_disk = {path.name for path in DATASET_DIR.iterdir()} - {"manifest.json"}
    assert on_disk == listed
    assert manifest["dataset_version"] == "v1"
    assert isinstance(manifest["seed"], int)


def test_counts_and_splits() -> None:
    manifest = _manifest()
    splits = manifest["splits"]
    by_split = Counter(entry["split"] for entry in manifest["documents"])

    assert by_split == {"clean": 20, "seeded": 12}
    assert len(splits["clean"]) == 20
    assert len(splits["seeded"]) == 12
    assert splits["smoke"] == splits["clean"][:5]
    assert not set(splits["clean"]) & set(splits["seeded"])


def test_gold_files_parse_and_cover_the_required_structure() -> None:
    for gold_file in _gold_files():
        invoice = _invoice(gold_file)
        assert invoice.currency == "EUR"
        assert invoice.supplier.name and invoice.supplier.vat_id
        assert invoice.bank.iban and invoice.bank.bic and invoice.bank.bank_name
        assert 1 <= len(invoice.line_items) <= 8
        assert invoice.supplier.name != NORDVALE.name


def test_clean_invoices_break_no_rule_and_use_19_percent_vat() -> None:
    earlier: list[Invoice] = []
    for gold_file in _gold_files():
        invoice = _invoice(gold_file)
        if gold_file["split"] == "clean":
            assert gold_file["expected_issues"] == []
            assert invoice.customer == NORDVALE
            assert all(
                item.vat_rate == EXPECTED_VAT_RATE for item in invoice.line_items
            )
            assert violated_rules(invoice, earlier) == set(), gold_file["document_id"]
        earlier.append(invoice)


def test_each_seeded_invoice_breaks_exactly_its_labelled_rule() -> None:
    earlier: list[Invoice] = []
    seeded_rules: list[RuleId] = []
    for gold_file in _gold_files():
        invoice = _invoice(gold_file)
        if gold_file["split"] == "seeded":
            expected = {
                RuleId(issue["rule_id"]) for issue in gold_file["expected_issues"]
            }
            assert len(expected) == 1
            assert violated_rules(invoice, earlier) == expected, gold_file[
                "document_id"
            ]
            seeded_rules.extend(expected)
        earlier.append(invoice)

    assert sorted(seeded_rules) == sorted(RuleId)  # one seeded invoice per rule


def test_duplicates_point_to_an_existing_clean_invoice() -> None:
    gold_files = {gold_file["document_id"]: gold_file for gold_file in _gold_files()}
    duplicates = [g for g in gold_files.values() if g["duplicate_of"] is not None]

    assert len(duplicates) == 2
    for duplicate in duplicates:
        original = gold_files[duplicate["duplicate_of"]]
        assert original["split"] == "clean"
        assert duplicate["gold"]["invoice_number"] == original["gold"]["invoice_number"]


@pytest.mark.parametrize(
    "entry", _manifest()["documents"], ids=lambda e: e["document_id"]
)
def test_pdf_is_single_page_with_key_values_in_its_text_layer(
    entry: dict[str, Any],
) -> None:
    reader = PdfReader(io.BytesIO((DATASET_DIR / entry["pdf"]).read_bytes()))
    gold = json.loads((DATASET_DIR / entry["gold"]).read_text(encoding="utf-8"))["gold"]
    text = reader.pages[0].extract_text()

    assert len(reader.pages) == 1
    assert gold["invoice_number"] in text
    assert f"{Decimal(gold['gross_total']):,.2f}" in text
    assert "Synthetic invoice" in text


def test_only_example_email_domains() -> None:
    for entry in _manifest()["documents"]:
        text = PdfReader(io.BytesIO((DATASET_DIR / entry["pdf"]).read_bytes())).pages[0]
        emails = re.findall(r"\S+@\S+", text.extract_text())
        assert emails, entry["document_id"]
        assert all(email.endswith(".example") for email in emails), emails
        assert all(email.isascii() for email in emails), emails
