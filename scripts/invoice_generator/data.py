"""Deterministic synthetic invoice data (v1: domestic German suppliers, 19% VAT)."""

import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from faker import Faker

from findora.invoices.company import NORDVALE
from findora.invoices.identifiers import de_vat_id_check_digit, iban_check_digits
from findora.invoices.models import BankDetails, Invoice, LineItem, Party
from findora.invoices.rules import EXPECTED_VAT_RATE

CENT = Decimal("0.01")

# Fictional banks ("Musterbank" and "Beispielbank" mean "sample bank").
FICTIONAL_BANKS: tuple[tuple[str, str, str], ...] = (
    # (bank name, BIC, 8-digit bank code used in the BBAN). Bank codes starting
    # with 99 lie outside the German regional ranges, so they are clearly fictional.
    ("Musterbank Nord AG", "MUSNDEH1XXX", "99010101"),
    ("Beispielbank Rhein eG", "BSPRDED1XXX", "99020202"),
    ("Musterbank Süd AG", "MUSSDEM1XXX", "99030303"),
    ("Beispielbank Elbe eG", "BSPEDEB1XXX", "99040404"),
)

# Goods a distribution company buys: (description, unit price range in EUR).
PRODUCTS: tuple[tuple[str, tuple[int, int]], ...] = (
    ("Pallet stretch film 500 mm", (12, 30)),
    ("Corrugated box 600x400x400", (1, 3)),
    ("Barcode label roll 100x50", (6, 15)),
    ("Hand pallet truck 2.5 t", (280, 450)),
    ("Euro pallet 1200x800", (14, 25)),
    ("Packing tape 50 mm x 66 m", (2, 5)),
    ("Shelf rack 2000x1000x500", (120, 260)),
    ("Safety gloves (pair)", (3, 9)),
    ("Thermal printer ribbon", (8, 20)),
    ("Plastic storage bin 40 l", (9, 22)),
    ("Bubble wrap roll 1 m x 50 m", (18, 40)),
    ("Strapping band PP 12 mm", (25, 55)),
    ("Hand-held barcode scanner", (90, 210)),
    ("Forklift battery service", (150, 400)),
    ("Shipping labels A6 (1000)", (20, 45)),
)

PAYMENT_TERMS_DAYS: tuple[int, ...] = (14, 30)


_ASCII_FOLDING = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def ascii_fold(text: str) -> str:
    """German umlauts to ASCII, for e-mail domains: `mühle` -> `muehle`."""
    return text.translate(_ASCII_FOLDING)


def money(value: Decimal) -> Decimal:
    """Round to whole cents, half up (product vision R3)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Supplier:
    party: Party
    bank: BankDetails
    email: str
    invoice_prefix: str


class InvoiceFactory:
    """Builds suppliers and consistent (clean) invoices from one seed."""

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.faker = Faker("de_DE")
        self.faker.seed_instance(seed)

    def vat_id(self) -> str:
        first_eight = str(self.rng.randint(1, 9)) + "".join(
            str(self.rng.randint(0, 9)) for _ in range(7)
        )
        return f"DE{first_eight}{de_vat_id_check_digit(first_eight)}"

    def bank(self) -> BankDetails:
        name, bic, bank_code = self.rng.choice(FICTIONAL_BANKS)
        account = f"{self.rng.randint(0, 10**10 - 1):010d}"
        bban = f"{bank_code}{account}"
        return BankDetails(
            iban=f"DE{iban_check_digits('DE', bban)}{bban}", bic=bic, bank_name=name
        )

    def supplier(self) -> Supplier:
        name = self.faker.company()
        initials = "".join(word[0] for word in name.split() if word[0].isalpha())
        prefix = (initials.upper() + "XX")[:3]
        domain = "".join(
            ch
            for ch in ascii_fold(name.split()[0].lower())
            if ch.isascii() and ch.isalpha()
        )
        return Supplier(
            party=Party(
                name=name,
                street=self.faker.street_address(),
                postal_code=self.faker.postcode(),
                city=self.faker.city(),
                country_code="DE",
                vat_id=self.vat_id(),
            ),
            bank=self.bank(),
            email=f"billing@{domain or 'supplier'}.example",
            invoice_prefix=prefix,
        )

    def line_items(
        self, count: int, vat_rate: Decimal = EXPECTED_VAT_RATE
    ) -> list[LineItem]:
        items = []
        for description, (low, high) in self.rng.sample(PRODUCTS, count):
            quantity = Decimal(self.rng.choice((1, 2, 3, 4, 5, 6, 10, 12, 20, 25, 50)))
            unit_price = money(Decimal(self.rng.randint(low * 100, high * 100)) / 100)
            items.append(
                LineItem(
                    description=description,
                    quantity=quantity,
                    unit_price=unit_price,
                    vat_rate=vat_rate,
                    net_amount=money(quantity * unit_price),
                )
            )
        return items

    def invoice(
        self,
        supplier: Supplier,
        sequence: int,
        line_count: int | None = None,
        vat_rate: Decimal = EXPECTED_VAT_RATE,
    ) -> Invoice:
        """A clean invoice: all fields present and all arithmetic consistent."""
        issue_date = date(2026, 1, 5) + timedelta(days=self.rng.randint(0, 320))
        items = self.line_items(line_count or self.rng.randint(1, 8), vat_rate)
        return with_totals(
            Invoice(
                invoice_number=f"{supplier.invoice_prefix}-2026-{sequence:05d}",
                issue_date=issue_date,
                delivery_date=issue_date - timedelta(days=self.rng.randint(0, 7)),
                due_date=issue_date
                + timedelta(days=self.rng.choice(PAYMENT_TERMS_DAYS)),
                currency="EUR",
                supplier=supplier.party,
                customer=NORDVALE,
                bank=supplier.bank,
                line_items=items,
            )
        )


def with_totals(invoice: Invoice) -> Invoice:
    """Set net, VAT and gross totals from the printed line items (one VAT rate)."""
    net_total = sum(
        (item.net_amount or Decimal(0) for item in invoice.line_items), Decimal(0)
    )
    rate = invoice.line_items[0].vat_rate or Decimal(0)
    vat_total = money(net_total * rate / 100)
    return invoice.model_copy(
        update={
            "net_total": net_total,
            "vat_total": vat_total,
            "gross_total": net_total + vat_total,
        }
    )
