FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt && \
    pip install --no-cache-dir --prefix=/install fastapi uvicorn[standard] psutil

FROM python:3.11-slim AS runtime

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -r avv2 \
    && useradd -r -g avv2 -d /app -s /sbin/nologin avv2

COPY --from=builder /install /usr/local

WORKDIR /app

COPY pyproject.toml .
COPY src/ src/
COPY config/ config/
COPY scripts/ scripts/

RUN mkdir -p data/historical data/models data/logs secrets \
    && chown -R avv2:avv2 /app

USER avv2

ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    AVV_CONFIG_PATH=/app/config/settings.yaml \
    AVV_SECRETS_DIR=/app/secrets

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/api/v1/health || exit 1

CMD ["python", "-m", "uvicorn", "src.infrastructure.api_gateway:app", "--host", "0.0.0.0", "--port", "8000"]
