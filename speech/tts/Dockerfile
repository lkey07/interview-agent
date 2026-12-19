# syntax=docker/dockerfile:1.7
# Vietnamese/English TTS service: VieNeu-TTS v3 Turbo (Apache-2.0) on ONNX Runtime, CPU only.
# Same steps as the upstream docker/Dockerfile.cpu, pinned to one commit, serving the upstream
# OpenAI-compatible API (apps/openai_speech.py) instead of the Gradio UI.
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT="/opt/venv" \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/workspace/src:/workspace" \
    HF_HOME=/models \
    HOST=0.0.0.0 \
    PORT=8000 \
    VIENEU_BACKEND=onnx

COPY --from=ghcr.io/astral-sh/uv:0.9.17 /uv /bin/
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /workspace /opt/venv /models && chown -R app:app /workspace /opt/venv /models
WORKDIR /workspace

ADD --chown=app:app https://github.com/pnnbao97/VieNeu-TTS.git#e5013a1cadc2c754e292edc89bc7da0abfb42c96 /tmp/vieneu
USER app
RUN cp /tmp/vieneu/pyproject.toml /tmp/vieneu/uv.lock ./ \
    && uv sync --frozen --no-dev --no-install-project --no-build \
    && cp -r /tmp/vieneu/src /tmp/vieneu/apps /tmp/vieneu/config.yaml /tmp/vieneu/LICENSE /tmp/vieneu/NOTICE ./ \
    && mkdir -p examples && cp -r /tmp/vieneu/examples/audio_ref examples/ \
    && rm -rf /tmp/vieneu

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=300s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"
CMD ["python", "-m", "apps.openai_speech"]
