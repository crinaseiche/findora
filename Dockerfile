# syntax=docker/dockerfile:1
# Multi-stage image for Findora (T05).
#   base    - Python 3.14 + uv + locked runtime dependencies + the findora package
#   runtime - what `docker compose up` runs: no dev tools, non-root user
#   dev     - runtime + dev dependency group (pytest, ruff, faker, reportlab) + tests,
#             invoice generator and gold dataset, for CI-like test runs

FROM python:3.14-slim AS base

# Pinned uv binary from the official image (matches the local uv version).
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# 1) Dependencies only: this layer is reused until pyproject.toml/uv.lock change.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# 2) The application package itself (non-editable install into the venv).
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

RUN useradd --create-home --uid 1000 findora \
    && mkdir -p /data/documents \
    && chown findora:findora /data/documents


FROM base AS runtime
USER findora
EXPOSE 8000
CMD ["uvicorn", "findora.main:app", "--host", "0.0.0.0", "--port", "8000"]


FROM base AS dev
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-editable
COPY --chown=findora:findora tests ./tests
# Invoice generator and gold dataset v1 (T07): dev image only.
COPY --chown=findora:findora scripts ./scripts
COPY --chown=findora:findora datasets ./datasets
# Hook scripts are tested by the suite (tests/hooks, T06A); dev image only.
COPY --chown=findora:findora .claude/hooks ./.claude/hooks
# pytest writes .pytest_cache into /app; avoid re-owning (and copying) the venv.
RUN chown findora:findora /app
USER findora
CMD ["pytest", "-rs"]
