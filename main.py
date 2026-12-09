from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from langchain_google_genai.chat_models import GoogleAPIError

from extraction_service import ExtractionService
from schemas import ExtractionRequest, ExtractionResponse

app = FastAPI(title="Findora API")


@lru_cache(maxsize=1)
def get_extraction_service() -> ExtractionService:
    """Create the extraction service on first use, not at import time.

    Tests replace it via `app.dependency_overrides[get_extraction_service]`.
    """
    return ExtractionService()


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/v1/extractions", response_model=ExtractionResponse)
def extract_information(
    request: ExtractionRequest,
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
):
    try:
        return service.extract(request.text)
    except GoogleAPIError as exc:
        raise HTTPException(
            status_code=503, detail="AI provider is temporarily unavailable."
        ) from exc
