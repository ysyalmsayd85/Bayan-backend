#!/usr/bin/env bash
set -euo pipefail

# Independent Book Import / Harvest worker.
# Does not start API/Bot/Core worker.
# Requires DATABASE_URL and REDIS_URL. Honors BOOK_IMPORT_ENABLED.

if [ -z "${DATABASE_URL:-}" ]; then
  echo "[book-import] DATABASE_URL is required" >&2
  exit 1
fi
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"

if [ "${BOOK_IMPORT_ENABLED:-true}" = "false" ] || [ "${BOOK_IMPORT_ENABLED:-1}" = "0" ]; then
  echo "[book-import] BOOK_IMPORT_ENABLED=false; not starting."
  exit 0
fi

exec uv run --no-sync python -m entrypoints.book_import_worker_main
