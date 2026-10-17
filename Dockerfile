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

# pg_dump refuses to dump a server whose major version is newer than the
# client ("aborting because of server version mismatch").  Debian's default
# ``postgresql-client`` is PostgreSQL 17, but Neon now runs 18.x, so pull the
# matching client from the official PGDG apt repository.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    gnupg \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt $(. /etc/os-release && echo "$VERSION_CODENAME")-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends \
    postgresql-client-18 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /app/data/backups && chown -R bayan:bayan /app/data

COPY --from=builder /usr/local/bin/uv /usr/local/bin/uv
COPY --from=builder /app/.venv /app/.venv

COPY --chown=bayan:bayan . .
RUN chown -R bayan:bayan /app && \
    chmod +x /app/start_api_and_bot.sh

ENV PYTHONPATH=/app
ENV HOME=/app

USER bayan

EXPOSE 8000
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:${PORT:-8000}/health/ready || exit 1

CMD ["./start_api_and_bot.sh"]
