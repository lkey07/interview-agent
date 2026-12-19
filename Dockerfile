# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.6 AS uv_bin

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=0

WORKDIR /app

COPY --from=uv_bin /uv /usr/local/bin/uv

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev

# Separate CPU-only PyTorch layer so edits to backend/pyproject.toml never re-install PyTorch.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system --index-url https://download.pytorch.org/whl/cpu torch torchvision

# Install project dependencies before copying source code so code edits preserve full cache.
COPY backend/pyproject.toml /app/backend/pyproject.toml
RUN mkdir -p /app/backend/src/interview_core /app/backend/src/interview_app \
    && touch /app/backend/src/interview_core/__init__.py /app/backend/src/interview_app/__init__.py

RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system \
      --extra-index-url https://download.pytorch.org/whl/cpu \
      --index-strategy unsafe-best-match \
      -e '/app/backend[gemini,openai,rag]'

# Editable install above already registers /app/backend/src; no second pip install needed on code edits.
COPY skills /app/skills
COPY backend/src /app/backend/src

CMD ["uvicorn", "interview_app.runtime:app", "--host", "0.0.0.0", "--port", "8000"]
