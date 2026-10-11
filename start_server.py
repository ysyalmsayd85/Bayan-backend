"""Load .env and start the API server."""

from __future__ import annotations

import os
import sys

# Load .env manually
env_path = os.path.join(os.path.dirname(__file__), ".env")
if os.path.exists(env_path):
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())

if not os.environ.get("ADMIN_API_KEY"):
    print("[WARN] ADMIN_API_KEY is not set. Admin endpoints will return 503.", flush=True)

from entrypoints.api_main import app

if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT") or os.environ.get("PORT", "8000"))
    workers = int(os.environ.get("API_WORKERS", "1"))
    log_level = os.environ.get("API_LOG_LEVEL", "info")
    if workers > 1 and sys.platform == "win32":
        workers = 1  # uvicorn workers are Unix-only
    print(f"[start_server] Starting with {workers} worker(s) on {host}:{port}.", flush=True)
    uvicorn.run(
        app,
        host=host,
        port=port,
        workers=workers,
        log_level=log_level,
    )
