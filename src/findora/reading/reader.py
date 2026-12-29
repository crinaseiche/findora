"""Reads a digital PDF into layout-preserving text with pypdf (ADR-0006).

pypdf's layout mode keeps table rows on one line and keeps the gap between
side-by-side columns. Runs of spaces used for alignment are squeezed to a
two-space column gap, which keeps the structure at a fraction of the tokens.
"""

import io
import logging
import re
import time
from dataclasses import dataclass

import pypdf
from pypdf.errors import PyPdfError

from findora.reading.errors import (
    EncryptedPdfError,
    NotAPdfError,
    NoTextLayerError,
    TooManyPagesError,
)

logger = logging.getLogger(__name__)

# v1 processes single-page invoices only (product vision R1).
MAX_PAGES = 1

READER_NAME = "pypdf-layout"
READER_VERSION = pypdf.__version__

# pypdf raises its own errors for most malformed files, but a damaged file can
# also surface as a plain Python error from deep inside the parser.
_PARSER_ERRORS: tuple[type[Exception], ...] = (
    PyPdfError,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
    OSError,
)

_ALIGNMENT_SPACES = re.compile(r" {3,}")
_EXTRA_BLANK_LINES = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class ReadDocument:
    text: str
    page_count: int
    reader: str
    reader_version: str
    elapsed_ms: float


def squeeze_layout_text(text: str) -> str:
    """Squeeze alignment padding: 3+ spaces become 2, 2+ blank lines become 1."""
    lines = [_ALIGNMENT_SPACES.sub("  ", line.rstrip()) for line in text.splitlines()]
    return _EXTRA_BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def read_pdf(data: bytes) -> ReadDocument:
    """Return the text of a single-page digital PDF.

    Raises:
        NotAPdfError: not a PDF, or a PDF that cannot be parsed.
        EncryptedPdfError: the PDF is encrypted.
        TooManyPagesError: more than `MAX_PAGES` pages.
        NoTextLayerError: no extractable text (blank or scanned).
    """
    started = time.perf_counter()
    if data.lstrip()[:5] != b"%PDF-":
        raise NotAPdfError("The file is not a PDF.")
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise EncryptedPdfError("Encrypted PDFs are not supported.")
        page_count = len(reader.pages)
        if page_count == 0:
            raise NotAPdfError("The PDF has no pages.")
        if page_count > MAX_PAGES:
            raise TooManyPagesError(
                f"The PDF has {page_count} pages; at most {MAX_PAGES} is supported."
            )
        raw_text = reader.pages[0].extract_text(extraction_mode="layout")
    except _PARSER_ERRORS as exc:
        # The type only (never the message, which may quote content), so a
        # programming error masked as an unreadable PDF can still be diagnosed.
        logger.debug("PDF parsing failed: %s", type(exc).__name__)
        raise NotAPdfError("The PDF could not be read.") from exc

    text = squeeze_layout_text(raw_text)
    if not text:
        raise NoTextLayerError("The PDF has no text layer (blank or scanned).")

    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "Read PDF: %d page(s), %d characters, %.0f ms",
        page_count,
        len(text),
        elapsed_ms,
    )
    return ReadDocument(
        text=text,
        page_count=page_count,
        reader=READER_NAME,
        reader_version=READER_VERSION,
        elapsed_ms=elapsed_ms,
    )
