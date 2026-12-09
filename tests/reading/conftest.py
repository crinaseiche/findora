"""Small PDF fixtures for reader error cases, drawn with ReportLab (dev dependency)."""

import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas


def make_pdf(pages: list[str], *, encrypt: str | None = None) -> bytes:
    """A PDF with one page per entry; an empty string gives a blank page."""
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1, encrypt=encrypt)
    for text in pages:
        if text:
            canvas.drawString(72, 720, text)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


@pytest.fixture
def one_page_pdf() -> bytes:
    return make_pdf(["Invoice number: TEST-1"])


@pytest.fixture
def two_page_pdf() -> bytes:
    return make_pdf(["Page one", "Page two"])


@pytest.fixture
def blank_pdf() -> bytes:
    return make_pdf([""])


@pytest.fixture
def encrypted_pdf() -> bytes:
    return make_pdf(["Secret invoice"], encrypt="owner-password")
