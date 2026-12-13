# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.14-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.17
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE} AS builder
WORKDIR /app
COPY --from=uv /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --system-certs --no-dev --frozen

FROM ${PYTHON_IMAGE} AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
COPY --from=builder /app/.venv .venv
COPY src/ src/
USER 10001:10001
CMD ["/app/.venv/bin/uvicorn", "app.bootstrap:build_app", "--factory", "--host", "0.0.0.0", "--port", "8006", "--no-access-log", "--no-proxy-headers"]
