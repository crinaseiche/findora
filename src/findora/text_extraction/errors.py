"""Domain errors for text extraction.

The service translates provider-specific exceptions into these, so the API
layer maps domain errors to HTTP without knowing which LLM provider is used.
"""


class TextExtractionError(Exception):
    """Base class for text extraction failures."""


class ProviderNotConfiguredError(TextExtractionError):
    """The LLM provider credentials or model are not configured."""


class ProviderUnavailableError(TextExtractionError):
    """The LLM provider failed or could not be reached."""


class InvalidProviderResponseError(TextExtractionError):
    """The LLM provider returned no usable structured output."""
