"""Legacy free-text extraction endpoint. Its contract must stay unchanged."""

from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends

from findora.config import Settings, get_settings
from findora.text_extraction.errors import ProviderNotConfiguredError
from findora.text_extraction.schemas import ExtractionRequest, ExtractionResponse
from findora.text_extraction.service import (
    ExtractionService,
    build_gemini_extraction_service,
)

router = APIRouter()


@lru_cache(maxsize=4)
def _cached_gemini_service(api_key: str, model: str) -> ExtractionService:
    return build_gemini_extraction_service(api_key=api_key, model=model)


def get_extraction_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ExtractionService:
    """Provide the extraction service, created once per configuration.

    Tests replace it via `app.dependency_overrides[get_extraction_service]`.
    """
    if settings.gemini_api_key is None or not settings.gemini_model:
        raise ProviderNotConfiguredError("AI provider is not configured.")
    return _cached_gemini_service(
        settings.gemini_api_key.get_secret_value(), settings.gemini_model
    )


@router.post("/api/v1/extractions", response_model=ExtractionResponse)
def extract_information(
    request: ExtractionRequest,
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
) -> ExtractionResponse:
    return service.extract(request.text)
