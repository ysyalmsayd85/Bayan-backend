#!/usr/bin/env bash
# Stand up the local test stack (Postgres + Redis), apply migrations, run the
# integration suite.  Tears the stack down on exit.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$ROOT/docker-compose.test.yml"
TEST_DB_URL="${TEST_DB_URL:-postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test}"
REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
TEARDOWN="${TEARDOWN:-1}"
UP="${UP:-1}"


_trap() {
  if [ "$UP" = "1" ]; then
    echo "==> Tearing down test stack"
    docker compose -f "$COMPOSE_FILE" down -v --remove-orphans 2>/dev/null || true
  fi
}
if [ "$TEARDOWN" = "1" ]; then
  trap _trap EXIT
fi

if [ "$UP" = "1" ]; then
  echo "==> Starting test stack (postgres + redis)"
  docker compose -f "$COMPOSE_FILE" up -d --wait || { echo "ERROR: failed to start test stack"; exit 1; }
fi

export DATABASE_URL="$TEST_DB_URL"
export REDIS_URL="$REDIS_URL"
export OTEL_TRACES_EXPORTER="none"
export JWT_SECRET_KEY="test_jwt_secret_key_32_chars_long!!"
export ADMIN_API_KEY="ci-test-admin-key"
export API_WORKERS="1"
export STORAGE_BACKEND="local"
export ADMIN_USERNAME="test_admin"
export ADMIN_FULL_NAME="Test Admin"
export API_CORS_ORIGINS='["http://localhost:3000"]'

echo "==> Applying migrations"
uv run alembic upgrade head

echo "==> Running integration suite"
cd "$ROOT"
uv run pytest tests/integration -m integration -v --timeout=60 "$@"