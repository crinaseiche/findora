from typing import Annotated

from fastapi import APIRouter, Depends

from findora.persistence.db import DatabaseStatus, get_database_status

router = APIRouter()


# response_model=None keeps the documented contract identical to the original
# untyped endpoint (an untyped response schema) while keeping the type hint.
@router.get("/health", response_model=None)
def health_check(
    database: Annotated[DatabaseStatus, Depends(get_database_status)],
) -> dict[str, str]:
    # Liveness plus database status. `status` stays "ok" whenever the process is
    # alive (unchanged contract); `database` is additive: "ok", "unavailable" or
    # "not_configured". (A comment, not a docstring: FastAPI would publish a
    # docstring as the OpenAPI description, changing the snapshotted contract.)
    return {"status": "ok", "database": database.value}
