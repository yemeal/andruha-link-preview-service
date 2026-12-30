# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.14-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.17
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE} AS base
# CI selects signed Debian indexes by timestamp. Local builds keep the live mirror.
ARG DEBIAN_SNAPSHOT
RUN if [ -n "${DEBIAN_SNAPSHOT}" ]; then \
        printf '%s\n' \
          "deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}/ bookworm main" \
          "deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}/ bookworm-updates main" \
          "deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}/ bookworm-security main" \
          > /etc/apt/sources.list && rm /etc/apt/sources.list.d/debian.sources || exit 1; \
    fi \
    && apt-get update --error-on=any \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade --yes --with-new-pkgs --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

FROM base AS builder
WORKDIR /app
COPY --from=uv /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --system-certs --no-dev --frozen

FROM builder AS runtime-files
RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /bin/false appuser
RUN --mount=type=bind,source=scripts/assemble_runtime.py,target=/tmp/assemble_runtime.py \
    python /tmp/assemble_runtime.py /runtime-root .venv

FROM scratch AS runtime
COPY --from=runtime-files /runtime-root/ /
WORKDIR /app
ENV LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src PATH="/app/.venv/bin:$PATH"
COPY --from=builder /app/.venv .venv
COPY src/ src/
USER 10001:10001
CMD ["/app/.venv/bin/uvicorn", "app.bootstrap:build_app", "--factory", "--host", "0.0.0.0", "--port", "8006", "--no-access-log", "--no-proxy-headers"]
