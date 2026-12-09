"""FastAPI application entry point: `uvicorn findora.main:app`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from findora.api import extractions, health
from findora.api.error_handlers import register_error_handlers
from findora.config import get_settings
from findora.logging_config import configure_logging


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Settings (and .env) are read at startup, not at import time.
    configure_logging(get_settings().log_level)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Findora API", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(extractions.router)
    register_error_handlers(app)
    return app


app = create_app()
