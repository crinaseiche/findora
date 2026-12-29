"""Builds gold dataset v1: 20 clean and 12 error-seeded invoices, plus a manifest.

Each seeded invoice breaks exactly one rule. The PDF prints the erroneous values
and the gold file holds what is printed, so extraction accuracy stays measurable
against the document itself.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from findora.invoices.models import Invoice, Party
from findora.invoices.rules import EXPECTED_VAT_RATE, RuleId
from scripts.invoice_generator import DATASET_VERSION, GENERATOR_VERSION
from scripts.invoice_generator.data import InvoiceFactory, Supplier, money, with_totals
from scripts.invoice_generator.layout import LAYOUT_NAME, render_invoice

CLEAN_COUNT = 20
SUPPLIER_COUNT = 12
SMOKE_SIZE = 5


@dataclass(frozen=True)
class ExpectedIssue:
    rule_id: RuleId
    field: str


@dataclass
class DatasetDocument:
    document_id: str
    split: str  # "clean" or "seeded"
    invoice: Invoice
    supplier: Supplier
    expected_issues: list[ExpectedIssue] = field(default_factory=list)
    duplicate_of: str | None = None
    note: str | None = None

    def gold_json(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "dataset_version": DATASET_VERSION,
            "layout": LAYOUT_NAME,
            "split": self.split,
            "gold": self.invoice.model_dump(mode="json"),
            "expected_issues": [
                {"rule_id": issue.rule_id.value, "field": issue.field}
                for issue in self.expected_issues
            ],
            "duplicate_of": self.duplicate_of,
        }


Seeder = Callable[[InvoiceFactory, Invoice], tuple[Invoice, ExpectedIssue]]


def _seed_line_net(
    factory: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    # The printed line amount is wrong; totals are consistent with what is printed.
    items = [item.model_copy() for item in invoice.line_items]
    index = factory.rng.randrange(len(items))
    items[index].net_amount = money(
        (items[index].net_amount or Decimal(0)) + Decimal("10.00")
    )
    seeded = with_totals(invoice.model_copy(update={"line_items": items}))
    return seeded, ExpectedIssue(
        RuleId.LINE_NET_MISMATCH, f"line_items[{index}].net_amount"
    )


def _seed_net_total(
    _f: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    # Net total does not match the lines; VAT and gross follow the printed net.
    net_total = (invoice.net_total or Decimal(0)) + Decimal("25.00")
    vat_total = money(net_total * EXPECTED_VAT_RATE / 100)
    seeded = invoice.model_copy(
        update={
            "net_total": net_total,
            "vat_total": vat_total,
            "gross_total": net_total + vat_total,
        }
    )
    return seeded, ExpectedIssue(RuleId.NET_TOTAL_MISMATCH, "net_total")


def _seed_vat_total(
    _f: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    vat_total = (invoice.vat_total or Decimal(0)) + Decimal("5.00")
    seeded = invoice.model_copy(
        update={
            "vat_total": vat_total,
            "gross_total": (invoice.net_total or Decimal(0)) + vat_total,
        }
    )
    return seeded, ExpectedIssue(RuleId.VAT_TOTAL_MISMATCH, "vat_total")


def _seed_gross_total(
    _f: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    seeded = invoice.model_copy(
        update={"gross_total": (invoice.gross_total or Decimal(0)) + Decimal("10.00")}
    )
    return seeded, ExpectedIssue(RuleId.GROSS_TOTAL_MISMATCH, "gross_total")


def _seed_missing_delivery_date(
    _f: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    # The date of supply is required on German invoices; here it is not printed.
    seeded = invoice.model_copy(update={"delivery_date": None})
    return seeded, ExpectedIssue(RuleId.REQUIRED_FIELD_MISSING, "delivery_date")


def _seed_due_before_issue(
    _f: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    assert invoice.issue_date is not None
    seeded = invoice.model_copy(
        update={"due_date": invoice.issue_date - timedelta(days=5)}
    )
    return seeded, ExpectedIssue(RuleId.DUE_DATE_BEFORE_ISSUE_DATE, "due_date")


def _seed_invalid_iban(
    factory: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    # Change one account digit; the check digits no longer match.
    iban = invoice.bank.iban or ""
    position = len(iban) - 1 - factory.rng.randrange(6)
    digit = str((int(iban[position]) + 1) % 10)
    bank = invoice.bank.model_copy(
        update={"iban": iban[:position] + digit + iban[position + 1 :]}
    )
    return invoice.model_copy(update={"bank": bank}), ExpectedIssue(
        RuleId.IBAN_INVALID, "bank.iban"
    )


def _seed_other_customer(
    factory: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    # Addressed to another (fictional) company, not to Nordvale.
    other = Party(
        name="Westbrook Logistics GmbH",
        street=factory.faker.street_address(),
        postal_code=factory.faker.postcode(),
        city=factory.faker.city(),
        country_code="DE",
        vat_id=factory.vat_id(),
    )
    return invoice.model_copy(update={"customer": other}), ExpectedIssue(
        RuleId.CUSTOMER_MISMATCH, "customer"
    )


def _seed_invalid_vat_id(
    _f: InvoiceFactory, invoice: Invoice
) -> tuple[Invoice, ExpectedIssue]:
    vat_id = invoice.supplier.vat_id or ""
    wrong_check_digit = str((int(vat_id[-1]) + 1) % 10)
    supplier = invoice.supplier.model_copy(
        update={"vat_id": vat_id[:-1] + wrong_check_digit}
    )
    return invoice.model_copy(update={"supplier": supplier}), ExpectedIssue(
        RuleId.VAT_ID_INVALID, "supplier.vat_id"
    )


SINGLE_DOCUMENT_SEEDERS: tuple[Seeder, ...] = (
    _seed_line_net,
    _seed_net_total,
    _seed_vat_total,
    _seed_gross_total,
    _seed_missing_delivery_date,
    _seed_due_before_issue,
    _seed_invalid_iban,
    _seed_other_customer,
    _seed_invalid_vat_id,
)


def build_documents(seed: int) -> list[DatasetDocument]:
    """All 32 documents, fully determined by the seed."""
    factory = InvoiceFactory(seed)
    suppliers = [factory.supplier() for _ in range(SUPPLIER_COUNT)]
    sequence = 100
    documents: list[DatasetDocument] = []

    def next_id() -> str:
        return f"{len(documents) + 1:04d}"

    def next_sequence() -> int:
        nonlocal sequence
        sequence += factory.rng.randint(1, 40)
        return sequence

    for index in range(CLEAN_COUNT):
        supplier = suppliers[index % SUPPLIER_COUNT]
        documents.append(
            DatasetDocument(
                next_id(), "clean", factory.invoice(supplier, next_sequence()), supplier
            )
        )

    for seeder in SINGLE_DOCUMENT_SEEDERS:
        supplier = factory.rng.choice(suppliers)
        base = factory.invoice(
            supplier, next_sequence(), line_count=factory.rng.randint(2, 6)
        )
        invoice, issue = seeder(factory, base)
        documents.append(
            DatasetDocument(next_id(), "seeded", invoice, supplier, [issue])
        )

    # Unexpected VAT rate: a consistent invoice at the reduced 7% rate, one line.
    supplier = factory.rng.choice(suppliers)
    invoice = factory.invoice(
        supplier, next_sequence(), line_count=1, vat_rate=Decimal(7)
    )
    documents.append(
        DatasetDocument(
            next_id(),
            "seeded",
            invoice,
            supplier,
            [ExpectedIssue(RuleId.VAT_RATE_UNEXPECTED, "line_items[0].vat_rate")],
        )
    )

    # Confirmed duplicate: the same invoice sent again, marked as a copy.
    original = documents[2]
    documents.append(
        DatasetDocument(
            next_id(),
            "seeded",
            original.invoice.model_copy(deep=True),
            original.supplier,
            [ExpectedIssue(RuleId.DUPLICATE_INVOICE_CONFIRMED, "invoice_number")],
            duplicate_of=original.document_id,
            note="COPY",
        )
    )

    # Suspected duplicate: same supplier and number, different date and amounts.
    original = documents[7]
    reused = factory.invoice(original.supplier, 0)
    reused = reused.model_copy(
        update={"invoice_number": original.invoice.invoice_number}
    )
    documents.append(
        DatasetDocument(
            next_id(),
            "seeded",
            reused,
            original.supplier,
            [ExpectedIssue(RuleId.DUPLICATE_INVOICE_SUSPECTED, "invoice_number")],
            duplicate_of=original.document_id,
        )
    )
    return documents


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def write_dataset(seed: int, out_dir: Path) -> dict[str, Any]:
    """Write every PDF, gold file and `manifest.json`. Returns the manifest."""
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for document in build_documents(seed):
        pdf = render_invoice(
            document.invoice, supplier_email=document.supplier.email, note=document.note
        )
        gold = _json_bytes(document.gold_json())
        pdf_name, gold_name = (
            f"{document.document_id}.pdf",
            f"{document.document_id}.json",
        )
        (out_dir / pdf_name).write_bytes(pdf)
        (out_dir / gold_name).write_bytes(gold)
        entries.append(
            {
                "document_id": document.document_id,
                "split": document.split,
                "pdf": pdf_name,
                "pdf_sha256": _sha256(pdf),
                "gold": gold_name,
                "gold_sha256": _sha256(gold),
            }
        )

    clean = [entry["document_id"] for entry in entries if entry["split"] == "clean"]
    manifest = {
        "dataset": "invoices",
        "dataset_version": DATASET_VERSION,
        "generator_version": GENERATOR_VERSION,
        "layout": LAYOUT_NAME,
        "seed": seed,
        "splits": {
            "smoke": clean[:SMOKE_SIZE],
            "clean": clean,
            "seeded": [
                entry["document_id"] for entry in entries if entry["split"] == "seeded"
            ],
        },
        "documents": entries,
    }
    (out_dir / "manifest.json").write_bytes(_json_bytes(manifest))
    return manifest
