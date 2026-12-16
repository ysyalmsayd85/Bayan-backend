#!/usr/bin/env bash
set -euo pipefail

# ────────────────────────────────────────────────────────────────────────────
# start_api_and_bot.sh — Railway startup for Bayan Backend
#
# Starts four processes in the same container:
#   1. FastAPI API server on Railway's $PORT (public, externally routed),
#      honouring API_WORKERS (default 2).  Uvicorn's master process shares the
#      listening socket across workers, so all workers serve $PORT.
#   2. Telegram bot health server on port 8081 (internal only)
#   3. Background core worker (queue polling + daily discovery + auth jobs)
#      with its own health server on port 9090 (WORKER_HEALTH_PORT).
#   4. Dedicated library worker (book content extraction only, single instance)
#      — disable with LIBRARY_WORKER_ENABLED=false.
#
# Horizontal-scaling (sticky sessions) notes:
#   - The per-user download quota is Redis-backed (no sticky sessions needed).
#   - WebSocket connections are managed per-process, so a client pinned to one
#     worker only receives push notifications delivered to *that* worker's
#     consumer.  If the push-feature must fan-out across replicas, use sticky
#     sessions (or increase WebSocket consumer parallelism deliberately).
#   - Redis-backed rate limiting / quotas remain correct with any worker count.
#
# To disable optional sidecars set BOT_ENABLED=false and/or WORKER_ENABLED=false.
# To disable library extraction sidecar set LIBRARY_WORKER_ENABLED=false.
#
# IMPORTANT: Set JWT_SECRET_KEY in Railway environment variables.
#   If unset, the API generates an ephemeral key on each deploy, which
#   invalidates ALL active user sessions (forces re-login for every user).
# ────────────────────────────────────────────────────────────────────────────
if [ -z "${JWT_SECRET_KEY:-}" ]; then
  echo "[WARN] JWT_SECRET_KEY is not set — ALL sessions invalidated on every deploy!" >&2
  echo "[WARN] Set JWT_SECRET_KEY in Railway dashboard to persist sessions across restarts." >&2
fi

# Run database migrations (idempotent — safe on every boot)
echo "[start] Running database migrations..."
uv run --no-sync alembic upgrade head
echo "[start] Migrations complete."

# Start the FastAPI API server on Railway's $PORT (public, externally routed)
API_PORT="${PORT:-8000}"
API_WORKERS="${API_WORKERS:-2}"
if [ "$API_WORKERS" -lt 1 ]; then
  API_WORKERS=1
fi
if [ "$API_WORKERS" -gt 1 ]; then
  echo "[start] API starting with $API_WORKERS uvicorn workers on port $API_PORT"
  uv run --no-sync uvicorn entrypoints.api_main:app --host 0.0.0.0 --port "$API_PORT" --workers "$API_WORKERS" &
else
  echo "[start] API starting (single worker) on port $API_PORT"
  uv run --no-sync python -m entrypoints.api_main &
fi
API_PID=$!
echo "[start] API started (PID=$API_PID, port=$API_PORT, workers=$API_WORKERS)"

# Start the Telegram bot health server on 8081 (internal, never exposed)
# Set BOT_ENABLED=false or BOT_ENABLED=0 to disable the bot.
_BOT_DISABLED=false
if [ "${BOT_ENABLED:-true}" = "false" ] || [ "${BOT_ENABLED:-1}" = "0" ]; then
    _BOT_DISABLED=true
fi

if [ "$_BOT_DISABLED" = "false" ]; then
    HEALTH_PORT=8081 uv run --no-sync python -m entrypoints.bot_main &
    BOT_PID=$!
    echo "[start] Bot health server started (PID=$BOT_PID, port=8081)"
else
    echo "[start] Bot health server disabled (BOT_ENABLED=${BOT_ENABLED:-})"
fi

# Start the background core worker (auth/session/monitoring/backup jobs).
# Book import/harvest runs as an independent service (see below) unless
# BOOK_IMPORT_EMBED_IN_CORE_WORKER=true for legacy mode.
# Set WORKER_ENABLED=false or WORKER_ENABLED=0 to disable it.
_WORKER_DISABLED=false
if [ "${WORKER_ENABLED:-true}" = "false" ] || [ "${WORKER_ENABLED:-1}" = "0" ]; then
    _WORKER_DISABLED=true
fi

if [ "$_WORKER_DISABLED" = "false" ]; then
    uv run --no-sync python -m entrypoints.worker_main &
    WORKER_PID=$!
    echo "[start] Core worker started (PID=$WORKER_PID, health port=${WORKER_HEALTH_PORT:-9090})"
else
    echo "[start] Core worker disabled (WORKER_ENABLED=${WORKER_ENABLED:-})"
fi

# Start the independent Book Import / Harvest worker.
# This is isolated from API/Bot/Core worker; failures here must not stop core.
# Set BOOK_IMPORT_WORKER_ENABLED=false or BOOK_IMPORT_ENABLED=false to disable.
_BOOK_IMPORT_WORKER_DISABLED=false
if [ "${BOOK_IMPORT_WORKER_ENABLED:-false}" = "false" ] || [ "${BOOK_IMPORT_WORKER_ENABLED:-0}" = "0" ] || [ "${BOOK_IMPORT_ENABLED:-true}" = "false" ] || [ "${BOOK_IMPORT_ENABLED:-1}" = "0" ]; then
    _BOOK_IMPORT_WORKER_DISABLED=true
fi

if [ "$_BOOK_IMPORT_WORKER_DISABLED" = "false" ]; then
    uv run --no-sync python -m entrypoints.book_import_worker_main &
    BOOK_IMPORT_WORKER_PID=$!
    echo "[start] Book import worker started (PID=$BOOK_IMPORT_WORKER_PID, health port=${BOOK_IMPORT_WORKER_HEALTH_PORT:-9091})"
else
    echo "[start] Book import worker disabled (BOOK_IMPORT_WORKER_ENABLED=${BOOK_IMPORT_WORKER_ENABLED:-false}, BOOK_IMPORT_ENABLED=${BOOK_IMPORT_ENABLED:-true})"
fi

# Start the dedicated library worker (book content extraction only).
# IMPORTANT: run exactly ONE instance. The extraction query has no
# row-claim/lease lock; concurrent replicas may duplicate work.
# Set LIBRARY_WORKER_ENABLED=false or LIBRARY_WORKER_ENABLED=0 to disable it.
_LIBRARY_WORKER_DISABLED=false
if [ "${LIBRARY_WORKER_ENABLED:-true}" = "false" ] || [ "${LIBRARY_WORKER_ENABLED:-1}" = "0" ]; then
    _LIBRARY_WORKER_DISABLED=true
fi

if [ "$_LIBRARY_WORKER_DISABLED" = "false" ]; then
    uv run --no-sync python -m entrypoints.library_worker_main &
    LIBRARY_WORKER_PID=$!
    echo "[start] Library worker started (PID=$LIBRARY_WORKER_PID)"
else
    echo "[start] Library worker disabled (LIBRARY_WORKER_ENABLED=${LIBRARY_WORKER_ENABLED:-})"
fi

# Trap SIGTERM/SIGINT and forward to children
cleanup() {
    echo "[start] Shutting down..."
    kill -TERM "$API_PID" 2>/dev/null || true
    if [ "$_BOT_DISABLED" = "false" ]; then
        kill -TERM "$BOT_PID" 2>/dev/null || true
    fi
    if [ "$_WORKER_DISABLED" = "false" ]; then
        kill -TERM "$WORKER_PID" 2>/dev/null || true
    fi
    if [ "$_BOOK_IMPORT_WORKER_DISABLED" = "false" ]; then
        kill -TERM "$BOOK_IMPORT_WORKER_PID" 2>/dev/null || true
    fi
    if [ "$_LIBRARY_WORKER_DISABLED" = "false" ]; then
        kill -TERM "$LIBRARY_WORKER_PID" 2>/dev/null || true
    fi
    wait "$API_PID" 2>/dev/null || true
    if [ "$_BOT_DISABLED" = "false" ]; then
        wait "$BOT_PID" 2>/dev/null || true
    fi
    if [ "$_WORKER_DISABLED" = "false" ]; then
        wait "$WORKER_PID" 2>/dev/null || true
    fi
    if [ "$_BOOK_IMPORT_WORKER_DISABLED" = "false" ]; then
        wait "$BOOK_IMPORT_WORKER_PID" 2>/dev/null || true
    fi
    if [ "$_LIBRARY_WORKER_DISABLED" = "false" ]; then
        wait "$LIBRARY_WORKER_PID" 2>/dev/null || true
    fi
    echo "[start] Shutdown complete."
    exit 0
}
trap cleanup INT TERM

# ── Supervision loop ────────────────────────────────────────────────────────
# `wait -n` returns the exit status of the first child that terminates, but the
# old `wait -n ... || true` reduced it to 0 every time — so a crashed worker was
# logged as a clean "code=0" exit and never brought back. Capture the real
# status, treat a dead API as fatal (non-zero), and restart dead sidecars.
restart_sidecar() {
    case "$1" in
        bot)
            HEALTH_PORT=8081 uv run --no-sync python -m entrypoints.bot_main &
            BOT_PID=$!
            echo "[start] Bot health server restarted (PID=$BOT_PID)."
            ;;
        worker)
            uv run --no-sync python -m entrypoints.worker_main &
            WORKER_PID=$!
            echo "[start] Core worker restarted (PID=$WORKER_PID)."
            ;;
        book-import-worker)
            uv run --no-sync python -m entrypoints.book_import_worker_main &
            BOOK_IMPORT_WORKER_PID=$!
            echo "[start] Book import worker restarted (PID=$BOOK_IMPORT_WORKER_PID)."
            ;;
        library-worker)
            uv run --no-sync python -m entrypoints.library_worker_main &
            LIBRARY_WORKER_PID=$!
            echo "[start] Library worker restarted (PID=$LIBRARY_WORKER_PID)."
            ;;
    esac
}

while true; do
    _pids=("$API_PID")
    if [ "$_BOT_DISABLED" = "false" ]; then
        _pids+=("$BOT_PID")
    fi
    if [ "$_WORKER_DISABLED" = "false" ]; then
        _pids+=("$WORKER_PID")
    fi
    if [ "$_BOOK_IMPORT_WORKER_DISABLED" = "false" ]; then
        _pids+=("$BOOK_IMPORT_WORKER_PID")
    fi
    if [ "$_LIBRARY_WORKER_DISABLED" = "false" ]; then
        _pids+=("$LIBRARY_WORKER_PID")
    fi

    _status=0
    wait -n "${_pids[@]}" || _status=$?

    # A dead API is fatal: stop the container so Railway restarts it.
    if ! kill -0 "$API_PID" 2>/dev/null; then
        echo "[start] FATAL: API process exited (code=$_status) — stopping container." >&2
        if [ "$_BOT_DISABLED" = "false" ]; then
            kill -TERM "$BOT_PID" 2>/dev/null || true
            wait "$BOT_PID" 2>/dev/null || true
        fi
        if [ "$_WORKER_DISABLED" = "false" ]; then
            kill -TERM "$WORKER_PID" 2>/dev/null || true
            wait "$WORKER_PID" 2>/dev/null || true
        fi
        # Never report success for an API that died without a shutdown signal.
        if [ "$_status" -eq 0 ]; then
            _status=1
        fi
        exit "$_status"
    fi

    # Sidecars are non-fatal but must be brought back; a persistent daemon that
    # silently dies means jobs are never processed.
    if [ "$_BOT_DISABLED" = "false" ] && ! kill -0 "$BOT_PID" 2>/dev/null; then
        echo "[start] Bot health server exited (code=$_status) — restarting in 2s." >&2
        sleep 2
        restart_sidecar bot
    fi
    if [ "$_WORKER_DISABLED" = "false" ] && ! kill -0 "$WORKER_PID" 2>/dev/null; then
        echo "[start] Core worker exited (code=$_status) — restarting in 2s." >&2
        sleep 2
        restart_sidecar worker
    fi
    if [ "$_BOOK_IMPORT_WORKER_DISABLED" = "false" ] && ! kill -0 "$BOOK_IMPORT_WORKER_PID" 2>/dev/null; then
        echo "[start] Book import worker exited (code=$_status) — restarting in 2s." >&2
        sleep 2
        restart_sidecar book-import-worker
    fi
    if [ "$_LIBRARY_WORKER_DISABLED" = "false" ] && ! kill -0 "$LIBRARY_WORKER_PID" 2>/dev/null; then
        echo "[start] Library worker exited (code=$_status) — restarting in 2s." >&2
        sleep 2
        restart_sidecar library-worker
    fi
done