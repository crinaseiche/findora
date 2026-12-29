"""Renders an `Invoice` as a single-page A4 PDF ("standard-v1" layout).

`invariant=1` makes ReportLab omit the creation date and use a fixed document
ID, so the same invoice always gives byte-identical PDF output.
"""

import io
from datetime import date
from decimal import Decimal

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from findora.invoices.models import Invoice, Party

LAYOUT_NAME = "standard-v1"

MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)  # fmt: skip

PAGE_WIDTH, PAGE_HEIGHT = A4
LEFT = 50
RIGHT = PAGE_WIDTH - 50

# Line item table columns: (header, x position, right-aligned).
COLUMNS: tuple[tuple[str, float, bool], ...] = (
    ("Pos.", LEFT, False),
    ("Description", LEFT + 35, False),
    ("Qty", 345, True),
    ("Unit price", 415, True),
    ("VAT", 460, True),
    ("Amount (EUR)", RIGHT, True),
)


def format_date(value: date) -> str:
    """`2026-03-09` -> `09 Mar 2026` (independent of the system locale)."""
    return f"{value.day:02d} {MONTHS[value.month - 1]} {value.year}"


def format_amount(value: Decimal) -> str:
    """`1234.5` -> `1,234.50`."""
    return f"{value:,.2f}"


def format_quantity(value: Decimal) -> str:
    return f"{value.normalize():f}"


def format_rate(value: Decimal) -> str:
    return f"{value.normalize():f}%"


def format_iban(iban: str) -> str:
    """Print in groups of four, as on real invoices."""
    return " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))


def _address_lines(party: Party) -> list[str]:
    lines = [party.name or "", party.street or ""]
    lines.append(f"{party.postal_code or ''} {party.city or ''}".strip())
    lines.append("Germany" if party.country_code == "DE" else party.country_code or "")
    return [line for line in lines if line]


def render_invoice(
    invoice: Invoice, *, supplier_email: str, note: str | None = None
) -> bytes:
    """Draw the invoice. Fields that are `None` are not printed at all."""
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=0)
    canvas.setTitle(f"Invoice {invoice.invoice_number or ''}".strip())
    canvas.setAuthor("Findora synthetic invoice generator")
    canvas.setCreator("Findora synthetic invoice generator")

    supplier = invoice.supplier
    # Supplier header.
    canvas.setFont("Helvetica-Bold", 14)
    canvas.drawString(LEFT, PAGE_HEIGHT - 60, supplier.name or "")
    canvas.setFont("Helvetica", 9)
    y = PAGE_HEIGHT - 76
    for line in _address_lines(supplier)[1:]:
        canvas.drawString(LEFT, y, line)
        y -= 12
    if supplier.vat_id:
        canvas.drawString(LEFT, y, f"VAT ID: {supplier.vat_id}")
        y -= 12
    canvas.drawString(LEFT, y, f"Email: {supplier_email}")

    canvas.setFont("Helvetica-Bold", 22)
    canvas.drawRightString(RIGHT, PAGE_HEIGHT - 62, "INVOICE")
    if note:
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawRightString(RIGHT, PAGE_HEIGHT - 80, note)

    # Customer block.
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(LEFT, PAGE_HEIGHT - 160, "Bill to:")
    canvas.setFont("Helvetica", 10)
    y = PAGE_HEIGHT - 174
    customer = invoice.customer
    for line in _address_lines(customer):
        canvas.drawString(LEFT, y, line)
        y -= 13
    if customer.vat_id:
        canvas.drawString(LEFT, y, f"VAT ID: {customer.vat_id}")

    # Invoice details.
    details: list[tuple[str, str]] = []
    if invoice.invoice_number:
        details.append(("Invoice number:", invoice.invoice_number))
    if invoice.issue_date:
        details.append(("Invoice date:", format_date(invoice.issue_date)))
    if invoice.delivery_date:
        details.append(("Delivery date:", format_date(invoice.delivery_date)))
    if invoice.due_date:
        details.append(("Due date:", format_date(invoice.due_date)))
    if invoice.currency:
        details.append(("Currency:", invoice.currency))
    y = PAGE_HEIGHT - 160
    for label, value in details:
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(350, y, label)
        canvas.setFont("Helvetica", 10)
        canvas.drawRightString(RIGHT, y, value)
        y -= 14

    # Line items.
    y = PAGE_HEIGHT - 290
    canvas.setFont("Helvetica-Bold", 9)
    for header, x, right_aligned in COLUMNS:
        if right_aligned:
            canvas.drawRightString(x, y, header)
        else:
            canvas.drawString(x, y, header)
    canvas.line(LEFT, y - 5, RIGHT, y - 5)
    y -= 20
    canvas.setFont("Helvetica", 9)
    for position, item in enumerate(invoice.line_items, start=1):
        values = (
            str(position),
            item.description or "",
            format_quantity(item.quantity) if item.quantity is not None else "",
            format_amount(item.unit_price) if item.unit_price is not None else "",
            format_rate(item.vat_rate) if item.vat_rate is not None else "",
            format_amount(item.net_amount) if item.net_amount is not None else "",
        )
        for value, (_header, x, right_aligned) in zip(values, COLUMNS, strict=True):
            if right_aligned:
                canvas.drawRightString(x, y, value)
            else:
                canvas.drawString(x, y, value)
        y -= 16
    canvas.line(LEFT, y + 6, RIGHT, y + 6)

    # Totals.
    rates = {item.vat_rate for item in invoice.line_items if item.vat_rate is not None}
    vat_label = f"VAT {format_rate(rates.pop())}:" if len(rates) == 1 else "VAT:"
    totals = (
        ("Net amount:", invoice.net_total),
        (vat_label, invoice.vat_total),
        ("Total due (EUR):", invoice.gross_total),
    )
    y -= 14
    for label, amount in totals:
        if amount is None:
            continue
        canvas.setFont(
            "Helvetica-Bold" if label.startswith("Total") else "Helvetica", 10
        )
        canvas.drawString(350, y, label)
        canvas.drawRightString(RIGHT, y, format_amount(amount))
        y -= 15

    # Payment instructions.
    bank = invoice.bank
    y = 130
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(LEFT, y, "Payment details")
    canvas.setFont("Helvetica", 9)
    y -= 13
    if invoice.due_date:
        canvas.drawString(
            LEFT,
            y,
            f"Please transfer the total amount by {format_date(invoice.due_date)}, "
            f"quoting the invoice number.",
        )
        y -= 13
    for label, value in (
        ("Bank:", bank.bank_name),
        ("IBAN:", format_iban(bank.iban) if bank.iban else None),
        ("BIC:", bank.bic),
    ):
        if value:
            canvas.drawString(LEFT, y, f"{label} {value}")
            y -= 12

    canvas.setFont("Helvetica", 7)
    canvas.drawString(
        LEFT,
        40,
        "Synthetic invoice generated for testing. Not a real business document.",
    )

    canvas.showPage()
    canvas.save()
    return buffer.getvalue()
