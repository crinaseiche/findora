"""Map domain errors to HTTP responses (one place, provider-agnostic)."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from findora.text_extraction.errors import (
    InvalidProviderResponseError,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
)

PROVIDER_UNAVAILABLE_DETAIL = "AI provider is temporarily unavailable."
PROVIDER_NOT_CONFIGURED_DETAIL = "AI provider is not configured."
INVALID_PROVIDER_RESPONSE_DETAIL = "AI provider returned an invalid response."


async def _provider_unavailable(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=503, content={"detail": PROVIDER_UNAVAILABLE_DETAIL}
    )


async def _provider_not_configured(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=503, content={"detail": PROVIDER_NOT_CONFIGURED_DETAIL}
    )


async def _invalid_provider_response(
    _request: Request, _exc: Exception
) -> JSONResponse:
    return JSONResponse(
        status_code=502, content={"detail": INVALID_PROVIDER_RESPONSE_DETAIL}
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ProviderUnavailableError, _provider_unavailable)
    app.add_exception_handler(ProviderNotConfiguredError, _provider_not_configured)
    app.add_exception_handler(InvalidProviderResponseError, _invalid_provider_response)
