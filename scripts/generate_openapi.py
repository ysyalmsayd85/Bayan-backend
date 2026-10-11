#!/usr/bin/env python3
"""Regenerate docs/handoff/openapi.json from the running FastAPI app.

Usage:
    ENVIRONMENT=test JWT_SECRET_KEY=<key> ... python scripts/generate_openapi.py
"""

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("JWT_SECRET_KEY", "a" * 64)
os.environ.setdefault("BOT_TOKEN", "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11")
os.environ.setdefault("ADMIN_ID", "12345")
os.environ.setdefault("GROQ_API_KEY", "sk-test")
os.environ.setdefault("AUDIT_HMAC_KEY", "a" * 64)
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///test.db")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from presentation.api.app import create_app

app = create_app()
spec = app.openapi()
PROJECT_ROOT = Path(__file__).resolve().parent.parent
out = PROJECT_ROOT / "docs/handoff/openapi.json"
out.write_text(json.dumps(spec, indent=2))
print(f"Written {len(json.dumps(spec))} bytes, {len(spec['paths'])} paths to {out}")
