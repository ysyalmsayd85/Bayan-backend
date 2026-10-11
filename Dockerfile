# Stage 1: Build dependencies
FROM python:3.11-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Stage 2: Runtime image
FROM python:3.11-slim

RUN addgroup --system --gid 1001 bayan && \
    adduser --system --uid 1001 --ingroup bayan bayan

WORKDIR /app

RUN apt-get update && apt-get install -y \
    ca-certificates \
    curl \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /app/data/backups && chown -R bayan:bayan /app/data

COPY --from=builder /usr/local/bin/uv /usr/local/bin/uv
COPY --from=builder /app/.venv /app/.venv

COPY --chown=bayan:bayan . .
RUN chown -R bayan:bayan /app && \
    chmod +x /app/start_api_and_bot.sh /app/start_api.sh

ENV PYTHONPATH=/app
ENV HOME=/app

USER bayan

EXPOSE 8000
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:${PORT:-8000}/health/ready || exit 1

CMD ["./start_api_and_bot.sh"]
