#!/usr/bin/env bash
# Start the Bayan API server. All secrets must come from environment variables.
# Copy .env.example to .env and fill in the values before running.
set -euo pipefail

# These are fallback defaults for local development only.
# In production, ALL of these MUST be set via environment variables.
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
if [ -z "${DATABASE_URL:-}" ]; then
  echo "[WARN] DATABASE_URL not set. Using localhost default (postgres:postgres@localhost:5432/bayan)." >&2
  export DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/bayan"
fi

if [ -z "${GROQ_API_KEY:-}" ]; then
  echo "[WARN] GROQ_API_KEY is not set. LLM features will be disabled." >&2
fi
if [ -z "${JWT_SECRET_KEY:-}" ]; then
  echo "[WARN] JWT_SECRET_KEY is not set." >&2
  echo "[WARN] Generating ephemeral key — ALL existing sessions will be invalidated on next restart." >&2
  echo "[WARN] Set JWT_SECRET_KEY in .env or environment to persist sessions across restarts." >&2
  export JWT_SECRET_KEY="$(openssl rand -hex 32 2>/dev/null || python3 -c 'import secrets; print(secrets.token_hex(32))')"
fi
if [ -z "${ADMIN_ID:-}" ]; then
  echo "[WARN] ADMIN_ID is not set." >&2
fi

exec python -m uvicorn entrypoints.api_main:app --host 0.0.0.0 --port "${PORT:-8000}"
