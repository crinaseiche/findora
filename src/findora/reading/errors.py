"""Domain errors for PDF reading.

They are raised before any LLM call, so a file that cannot be processed never
costs money. Messages never contain document content.
"""


class ReadingError(Exception):
    """Base class for documents that cannot be read."""


class NotAPdfError(ReadingError):
    """The file is not a readable PDF."""


class EncryptedPdfError(ReadingError):
    """The PDF is encrypted."""


class TooManyPagesError(ReadingError):
    """The PDF has more pages than v1 supports (single-page invoices, R1)."""


class NoTextLayerError(ReadingError):
    """The PDF has no extractable text, e.g. a blank or scanned page (OCR is T26)."""
