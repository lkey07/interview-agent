# Vietnamese STT service: Gipformer 1.5 (MIT) on sherpa-onnx, CPU only.
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HOME=/models
RUN pip install --no-cache-dir \
        "fastapi>=0.115,<1" "uvicorn>=0.30,<1" "python-multipart>=0.0.9,<1" \
        "numpy>=1.26,<3" "huggingface-hub>=0.25,<1" \
        "sherpa-onnx==2.0.3" "sherpa-onnx-core==2.0.3" "sentencepiece>=0.2,<1" \
    && useradd --create-home --uid 1000 app && mkdir -p /models && chown app:app /models
WORKDIR /app
COPY --chown=app:app server.py hotwords.txt ./
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=120s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
