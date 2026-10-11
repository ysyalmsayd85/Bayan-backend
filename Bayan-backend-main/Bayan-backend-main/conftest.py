"""Root-level conftest for root-level test suites (test_security.py, test_business.py, etc.)."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from fastapi import FastAPI

# Ensure env vars are set before any application imports
# BAYAN_ENV_FILE="" keeps pydantic hermetic (see tests/conftest.py): the
# developer's local .env is ignored so default-assumption tests see CI parity.
os.environ.setdefault("BAYAN_ENV_FILE", "")
_ENV_DEFAULTS = {
    "BOT_TOKEN": "test_bot_token_12345",
    "ADMIN_ID": "42",
    "DATABASE_URL": "postgresql+asyncpg://postgres:postgres@localhost:5432/zamzam_test",
    "REDIS_URL": "redis://localhost:6379/0",
    "GROQ_API_KEY": "gsk_test_key_placeholder",
    "AUDIT_HMAC_KEY": "x" * 32,
    "ADMIN_API_KEY": "test-admin-key-123",
    "STORAGE_BACKEND": "local",
    "JWT_SECRET_KEY": "test_jwt_secret_key_32_chars_long!!",
    "API_CORS_ORIGINS": '["http://localhost:3000"]',
}
for key, val in _ENV_DEFAULTS.items():
    os.environ.setdefault(key, val)


@pytest.fixture(autouse=True)
def _clear_rate_limiters() -> None:
    """Clear in-memory rate limit buckets between tests to prevent 429 errors."""
    from presentation.api.admin_rate_limiter import _ADMIN_MEM_STORE
    from presentation.api.auth_rate_limiter import _AUTH_MEM_STORE
    from presentation.api.rate_limiter import _PER_USER_MEM_STORE

    _PER_USER_MEM_STORE._buckets.clear()
    _AUTH_MEM_STORE._buckets.clear()
    _ADMIN_MEM_STORE._buckets.clear()
    yield
    _PER_USER_MEM_STORE._buckets.clear()
    _AUTH_MEM_STORE._buckets.clear()
    _ADMIN_MEM_STORE._buckets.clear()


@pytest_asyncio.fixture
async def app() -> AsyncGenerator[FastAPI, None]:
    """Boot the full FastAPI app with its lifespan (P2-? ASGITransport client)."""
    from presentation.api.app import create_app

    async with LifespanManager(create_app()) as manager:
        yield manager.app


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Provide an httpx.AsyncClient wired to the ASGI app in-process.

    Uses ASGITransport + LifespanManager so tests run without a live
    server (previously this fixture required ``localhost:8000`` to be up).
    """
    from httpx import ASGITransport

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
