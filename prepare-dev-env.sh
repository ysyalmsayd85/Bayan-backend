#!/usr/bin/env bash
# prepare-dev-env.sh — idempotent local-development environment prep for Bayan.
#
# Recreates the full local environment WITHOUT re-downloading things that can
# be reused (Playwright browsers, Docker images, package-manager caches).
#
# Safe to re-run: existing .env files are left untouched (only missing keys
# are appended) and existing browser caches are reused.
#
# Usage:
#   ./prepare-dev-env.sh                     # full prep
#   SKIP_BROWSERS=1 ./prepare-dev-env.sh     # skip the browser step
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Real trees are double-nested (Bayan-backend-main/Bayan-backend-main) — auto-detect.
if [ -d "$REPO_ROOT/Bayan-backend-main/Bayan-backend-main" ]; then
  BACKEND="$REPO_ROOT/Bayan-backend-main/Bayan-backend-main"
else
  BACKEND="$REPO_ROOT/Bayan-backend-main"
fi
if [ -d "$REPO_ROOT/Bayan-frontend-main/Bayan-frontend-main" ]; then
  FRONTEND="$REPO_ROOT/Bayan-frontend-main/Bayan-frontend-main"
else
  FRONTEND="$REPO_ROOT/Bayan-frontend-main"
fi
INFRA_COMPOSE="$BACKEND/docker-compose.infra.yml"
BROWSERS_DIR="$REPO_ROOT/.cache/ms-playwright"

say()  { printf '\n[prepare] %s\n' "$*"; }
warn() { printf '[prepare][WARN] %s\n' "$*" >&2; }

# Replaces an existing KEY= line, or appends it if missing.
set_env_key() {
  local file="$1" key="$2" value="$3"
  if grep -qE "^${key}=" "$file"; then
    sed -i -E "s|^${key}=.*|${key}=${value}|" "$file"
  else
    printf '%s=%s\n' "$key" "$value" >> "$file"
  fi
}

rand_hex() {
  openssl rand -hex 32 2>/dev/null || python3 -c 'import secrets; print(secrets.token_hex(32))'
}

# ---------------------------------------------------------------------------
# 1. Backend environment (.env is gitignored — generated, never committed)
# ---------------------------------------------------------------------------
if [ ! -f "$BACKEND/.env" ]; then
  say "Creating Bayan-backend-main/.env from .env.example with local-dev values"
  cp "$BACKEND/.env.example" "$BACKEND/.env"

  # ADMIN_ID must be a positive integer for the API settings validator.
  # Use a throwaway placeholder (1) unless the real Telegram admin id is supplied.
  ADMIN_ID="${ADMIN_ID:-1}"
  set_env_key "$BACKEND/.env" ENVIRONMENT development
  set_env_key "$BACKEND/.env" COOKIE_SECURE false
  set_env_key "$BACKEND/.env" BILLING_MOCK_BILLING_ENABLED true
  set_env_key "$BACKEND/.env" DELIVERY_MODE stream
  set_env_key "$BACKEND/.env" STORAGE_BACKEND local
  set_env_key "$BACKEND/.env" OTEL_TRACES_EXPORTER none
  set_env_key "$BACKEND/.env" DATABASE_URL "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan"
  set_env_key "$BACKEND/.env" REDIS_URL "redis://localhost:6379/0"
  set_env_key "$BACKEND/.env" CORS_ORIGINS "http://localhost:3000,http://127.0.0.1:3000"
  set_env_key "$BACKEND/.env" BOT_TOKEN ""
  set_env_key "$BACKEND/.env" ADMIN_ID "$ADMIN_ID"
  set_env_key "$BACKEND/.env" ADMIN_USERNAME "local-admin"
  set_env_key "$BACKEND/.env" ADMIN_FULL_NAME "Local Admin"
  set_env_key "$BACKEND/.env" JWT_SECRET_KEY "$(rand_hex)"
  set_env_key "$BACKEND/.env" AUDIT_HMAC_KEY "$(rand_hex)"
  if [ "$ADMIN_ID" = "1" ]; then
    warn "ADMIN_ID is a placeholder (1) — set ADMIN_ID=<your telegram id> to use the admin account."
  fi
else
  say "Bayan-backend-main/.env already exists — leaving it untouched"
fi

# Dev-friendly rate-limit overrides: the shipped defaults (5 login attempts /
# 15 min, 60 requests / 60 s) 429 the local test suite and its CORS preflights.
#
# AUTH_REFRESH_RATE_LIMIT_ATTEMPTS is a SEPARATE budget (60 refreshes / 15 min
# per IP) and matters most: the limiter is per IP, so every Playwright test in
# a run draws from one budget, and the backend rotates refresh tokens per
# login. Once it is exhausted, POST /auth/refresh answers 429, the apiClient
# cannot mint an access token, and every subsequent request goes out
# unauthenticated — which surfaces on a tenant-scoped route as a misleading
# "Not Found" (GET /books/{id} is 404 anonymous, 200 authenticated) rather than
# an obvious rate-limit error. Raise it for local runs only; the shipped
# default of 60 is unchanged.
for pair in AUTH_RATE_LIMIT_ATTEMPTS=100 AUTH_RATE_LIMIT_WINDOW_MINUTES=15 RATE_LIMIT_REQUESTS=1000 RATE_LIMIT_WINDOW_SECONDS=60 AUTH_REFRESH_RATE_LIMIT_ATTEMPTS=2000 AUTH_REFRESH_RATE_LIMIT_WINDOW_MINUTES=15 AUTH_REGISTER_RATE_LIMIT_ATTEMPTS=200 AUTH_2FA_RATE_LIMIT_ATTEMPTS=200; do
  key="${pair%%=*}"
  if ! grep -qE "^${key}=" "$BACKEND/.env"; then
    printf '%s\n' "$pair" >> "$BACKEND/.env"
    say "  + added $key to backend .env (dev rate-limit override)"
  fi
done

# ---------------------------------------------------------------------------
# 2. Frontend environment (.env.local is gitignored — generated, not committed)
# ---------------------------------------------------------------------------
if [ ! -f "$FRONTEND/.env.local" ]; then
  say "Creating Bayan-frontend-main/.env.local from .env.example (localhost config)"
  cp "$FRONTEND/.env.example" "$FRONTEND/.env.local"
else
  say "Bayan-frontend-main/.env.local already exists — leaving it untouched"
fi

# ---------------------------------------------------------------------------
# 3. Infrastructure (PostgreSQL + Redis on 127.0.0.1)
# ---------------------------------------------------------------------------
if command -v docker >/dev/null 2>&1; then
  say "Starting PostgreSQL + Redis via docker-compose.infra.yml"
  if ! docker info >/dev/null 2>&1; then
    warn "Docker daemon is not running — start Docker, then re-run this script."
  else
    docker compose -f "$INFRA_COMPOSE" up -d
  fi
else
  warn "docker not found — start PostgreSQL and Redis yourself before running the backend."
fi

# ---------------------------------------------------------------------------
# 4. Backend dependencies + migrations
# ---------------------------------------------------------------------------
if [ -d "$BACKEND" ] && command -v uv >/dev/null 2>&1; then
  say "Installing backend dependencies (uv sync — uses the uv cache)"
  (cd "$BACKEND" && uv sync --quiet)
  say "Applying database migrations (alembic upgrade head — no-op if already current)"
  (cd "$BACKEND" && uv run alembic upgrade head)
fi

# ---------------------------------------------------------------------------
# 5. Frontend dependencies
# ---------------------------------------------------------------------------
if [ -d "$FRONTEND" ] && command -v pnpm >/dev/null 2>&1; then
  say "Installing frontend dependencies (pnpm install --prefer-offline)"
  (cd "$FRONTEND" && pnpm install --prefer-offline)
fi

# ---------------------------------------------------------------------------
# 6. Playwright browsers — cached next to the project so they are downloaded
#    once and reused on every re-prepare of this environment.
# ---------------------------------------------------------------------------
if [ "${SKIP_BROWSERS:-0}" != "1" ] && [ -d "$FRONTEND" ]; then
  say "Ensuring Playwright browsers are cached at $BROWSERS_DIR"
  mkdir -p "$BROWSERS_DIR"
  if [ -n "$(ls -A "$BROWSERS_DIR" 2>/dev/null)" ]; then
    say "  browsers already cached — nothing to download"
  elif [ -d "$HOME/.cache/ms-playwright" ] && [ -n "$(ls -A "$HOME/.cache/ms-playwright" 2>/dev/null)" ]; then
    say "  copying existing browsers from ~/.cache/ms-playwright (no download)"
    cp -a "$HOME/.cache/ms-playwright/." "$BROWSERS_DIR/"
  else
    say "  downloading Chromium into the project cache (one-time)"
    (cd "$FRONTEND" && PLAYWRIGHT_BROWSERS_PATH="$BROWSERS_DIR" pnpm exec playwright install chromium)
  fi
fi

say "Done."
printf '\nRun the app:\n'
printf '  Terminal 1 (infra):     docker compose -f %s up -d\n' "$INFRA_COMPOSE"
printf '  Terminal 2 (backend):   cd %s && uv run python -m entrypoints.api_main\n' "$BACKEND"
printf '  Terminal 3 (frontend):  cd %s && pnpm dev\n' "$FRONTEND"
printf '  e2e tests:              %s tests/e2e/auth.spec.ts --workers=1\n' "$REPO_ROOT/run-e2e.sh"