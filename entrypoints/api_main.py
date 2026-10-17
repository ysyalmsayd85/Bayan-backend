"""Bayan Central API Core — FastAPI application entry-point.

entrypoints/api_main.py
──────────────────────────────────────────────────────────────────────────────
Canonical API entrypoint — creates the FastAPI application and serves it via
Uvicorn when invoked directly as ``python -m entrypoints.api_main``.

Usage
    python -m entrypoints.api_main
    uvicorn entrypoints.api_main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from config.settings import get_settings
from shared.sentry import init_sentry

logger = logging.getLogger(__name__)

_settings = get_settings()
init_sentry(
    dsn=_settings.SENTRY_DSN,
    service_name="bayan-api",
    environment=_settings.SENTRY_ENVIRONMENT,
)

from presentation.api.app import create_app

app = create_app()

if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT") or os.environ.get("PORT", "8000"))
    workers = int(os.environ.get("API_WORKERS", "1"))
    reload = os.environ.get("API_RELOAD", "").lower() in ("1", "true")
    if workers > 1 and reload:
        logger.warning("[API] API_RELOAD is ignored when API_WORKERS>1 — reload is single-process only.")
        reload = False
    if workers > 1 or reload:
        # Uvicorn needs an import string to spawn worker/reloader subprocesses.
        uvicorn.run(
            "entrypoints.api_main:app",
            host=host,
            port=port,
            workers=workers,
            reload=reload,
        )
    else:
        # Reuse the app built above.  Passing the import string here made
        # uvicorn re-import this module and build a *second*, unused app — with
        # duplicate DB engines, connection pre-warm and seeding — which wastes
        # memory on every boot.
        uvicorn.run(app, host=host, port=port)
