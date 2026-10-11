"""Load .env and start the API server in background mode."""

import os
from pathlib import Path

_env_path = Path(".env")
if _env_path.exists():
    with _env_path.open() as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())

# WARNING: Do not hardcode admin keys. Set ADMIN_API_KEY in .env or env vars.
# If unset, admin endpoints may be unavailable.

import uvicorn

from entrypoints.api_main import app

if __name__ == "__main__":
    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="info")
