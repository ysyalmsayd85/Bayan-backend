#!/usr/bin/env bash
set -euo pipefail

# Gracefully stop independent book-import worker process(es).
PIDS=$(pgrep -f "python -m entrypoints.book_import_worker_main" || true)
if [ -z "$PIDS" ]; then
  echo "[book-import] no running book-import worker found"
  exit 0
fi
echo "[book-import] sending SIGTERM to: $PIDS"
kill -TERM $PIDS || true
for _ in $(seq 1 30); do
  sleep 1
  STILL=$(pgrep -f "python -m entrypoints.book_import_worker_main" || true)
  if [ -z "$STILL" ]; then
    echo "[book-import] stopped"
    exit 0
  fi
done
echo "[book-import] still running after timeout, sending SIGKILL: $STILL" >&2
kill -KILL $STILL || true
exit 1
