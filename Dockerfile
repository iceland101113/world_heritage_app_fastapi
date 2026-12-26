# syntax = docker/dockerfile:1

# ---- Frontend: Vite build -> public/vite (+ .vite/manifest.json) ----
FROM node:20-slim AS frontend
WORKDIR /app
COPY --link .yarnrc package.json yarn.lock ./
COPY --link .yarn/releases/ .yarn/releases/
RUN yarn install --frozen-lockfile
COPY --link vite.config.ts postcss.config.js ./
COPY --link app/frontend/ app/frontend/
RUN yarn build

# ---- Python dependencies (uv) ----
FROM python:3.12-slim AS python-deps
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY --link backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# ---- Runtime ----
FROM python:3.12-slim
LABEL fly_launch_runtime="python"

ARG UID=1000 \
    GID=1000
RUN groupadd -g $GID app && useradd -u $UID -g $GID --create-home --shell /bin/bash app

WORKDIR /app/backend
COPY --from=python-deps /app/backend/.venv /app/backend/.venv
COPY --link backend/ /app/backend/
COPY --link public/ /app/public/
COPY --from=frontend /app/public/vite /app/public/vite
# For `python -m app.cli import-heritages ../world_heritages_list_v2.csv` (manual only).
COPY --link world_heritages_list_v2.csv /app/

ENV PATH="/app/backend/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PUBLIC_DIR=/app/public

USER app:app
EXPOSE 8080
# One worker: the rate limiter and the /api/v1/world_heritages cache are in-process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
