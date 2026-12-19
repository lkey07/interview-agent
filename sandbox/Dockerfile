# syntax=docker/dockerfile:1.7
FROM python:3.12-slim
WORKDIR /judge
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install 'psycopg[binary]>=3.2,<4' wasmtime==51.0.0
ADD --checksum=sha256:6c1cddbb69ae09e87eee2906bdc70539bff5f2969818a6f8457d4e6a6eb67d4d https://github.com/vmware-labs/webassembly-language-runtimes/releases/download/python%2F3.12.0%2B20231211-040d5a6/python-3.12.0-wasi-sdk-20.0.tar.gz /tmp/python-wasi.tar.gz
RUN mkdir -p /opt/wasi && tar -xzf /tmp/python-wasi.tar.gz -C /opt/wasi && rm -f /tmp/python-wasi.tar.gz
COPY backend/src/interview_app/features/coding/bank.py interview_app/features/coding/bank.py
COPY backend/src/interview_app/features/coding/review.py interview_app/features/coding/review.py
COPY sandbox/*.py ./
ENV PYTHONPATH=/judge PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
CMD ["python", "worker.py"]
