"""Invoice extraction errors.

The provider errors are reused from the legacy feature, so the API layer (T13)
maps them to HTTP in the same way.
"""

from typing import Literal

from findora.invoice_extraction.metering import Metering
from findora.text_extraction.errors import InvalidProviderResponseError

UnusableReason = Literal["refusal", "max_tokens", "parsing_error", "no_output"]


class UnusableExtractionError(InvalidProviderResponseError):
    """The provider answered, but not with a usable invoice.

    The call was still billed, so the error carries the metering (for the T10
    cost cap) and the raw text output (for traceability, R11).
    """

    def __init__(self, reason: UnusableReason, metering: Metering, raw_output: str):
        super().__init__("AI provider returned an invalid response.")
        self.reason = reason
        self.metering = metering
        self.raw_output = raw_output
