"""The "Read" step: turns an uploaded PDF into text for extraction (T08, ADR-0006)."""

from findora.reading.errors import (
    EncryptedPdfError,
    NotAPdfError,
    NoTextLayerError,
    ReadingError,
    TooManyPagesError,
)
from findora.reading.reader import MAX_PAGES, ReadDocument, read_pdf

__all__ = [
    "MAX_PAGES",
    "EncryptedPdfError",
    "NoTextLayerError",
    "NotAPdfError",
    "ReadDocument",
    "ReadingError",
    "TooManyPagesError",
    "read_pdf",
]
