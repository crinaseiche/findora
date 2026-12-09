from fastapi import APIRouter

router = APIRouter()


# response_model=None keeps the documented contract identical to the original
# untyped endpoint (an untyped response schema) while keeping the type hint.
@router.get("/health", response_model=None)
def health_check() -> dict[str, str]:
    return {"status": "ok"}
