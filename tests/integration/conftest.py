"""Fixtures for integration tests — live Postgres + Redis stack, headless E2E.

Environment variables required by Settings() are injected at fixture setup (not
import time) so ``DATABASE_URL`` / ``REDIS_URL`` are always available before the
ASGI app boots.  Applying them at *run* time (not import time) keeps a full
``tests/ -m "not integration"`` pass from leaking integration-only overrides
(e.g. ``BILLING_MOCK_BILLING_ENABLED=true``) into the unit suite.
"""

from __future__ import annotations

import logging
import os
import socket
from collections.abc import AsyncIterator

import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from shared.tenant_context import TenantContext

# ── Required env vars (only set when not already present) ──────────────

_TEST_ENV = {
    "API_WORKERS": "1",
    "BOT_TOKEN": "test_bot_token_12345",
    "ADMIN_ID": "42",
    "DATABASE_URL": "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test",
    "GROQ_API_KEY": "gsk_test_key_placeholder",
    "AUDIT_HMAC_KEY": "x" * 32,
    "REDIS_URL": "redis://localhost:6379/0",
    "ADMIN_API_KEY": "test_admin_api_key_for_e2e",
    "STORAGE_BACKEND": "local",
    "ADMIN_USERNAME": "test_admin",
    "ADMIN_FULL_NAME": "Test Admin",
    "API_CORS_ORIGINS": '["http://localhost:3000"]',
    "JWT_SECRET_KEY": "test_jwt_secret_for_integration_tests_32chars!",
    # Tests never wire app.state.redis (FakeBot + no lifespan), so production
    # fail-closed rate limiting would 429 every non-exempt path. Run in
    # development mode so the limiter degrades to its in-memory store.
    "ENVIRONMENT": "development",
    # P5.5 — E2E billing checkout exercises the deterministic MockBillingAdapter
    # in the live stack (no Stripe API keys/network needed). Guarded: the
    # production guard only blocks mock-enablement when ENVIRONMENT=production.
    "BILLING_MOCK_BILLING_ENABLED": "true",
}

# ── Service-reachability probes ───────────────────────────────────────


def _service_reachable(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


_REDIS_AVAILABLE = _service_reachable("localhost", 6379)
_POSTGRES_AVAILABLE = _service_reachable("localhost", 5432)
_SERVICES_AVAILABLE = _REDIS_AVAILABLE and _POSTGRES_AVAILABLE

# ── Markers & collection hooks ────────────────────────────────────────

_logger = logging.getLogger(__name__)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip e2e/load tests when Redis/Postgres are not available.

    Also auto-mark every test under tests/integration/ with the
    ``integration`` marker so ``pytest -m integration`` selects them.
    """
    for item in items:
        # Auto-mark integration tests based on file path
        parts = str(item.path).replace("\\", "/").split("/")
        if "integration" in parts and not any(m.name == "integration" for m in item.own_markers):
            item.add_marker(pytest.mark.integration)

        if _SERVICES_AVAILABLE:
            continue
        if item.get_closest_marker("e2e") is not None or item.get_closest_marker("load") is not None:
            item.add_marker(pytest.mark.skip(reason="Requires Redis and Postgres (not available in this environment)"))


# ── Autouse fixtures ──────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _inject_integration_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply the integration-only env vars at test run time.

    Intentional fixture (not import-time ``os.environ.setdefault``): a full
    ``tests/ -m "not integration"`` pass still *imports* this conftest during
    collection, and import-time writes would leak integration overrides into
    the unit suite.  ``monkeypatch`` restores the original values afterwards.
    """
    for _k, _v in _TEST_ENV.items():
        if _k not in os.environ:
            monkeypatch.setenv(_k, _v)


@pytest.fixture(autouse=True)
def _reset_tenant_context() -> None:
    TenantContext.reset()


@pytest.fixture(autouse=True)
def _disable_otel_export(monkeypatch: pytest.MonkeyPatch) -> None:
    """Disable OTLP export so lifespan telemetry doesn't block teardown."""
    monkeypatch.setenv("OTEL_TRACES_EXPORTER", "none")


@pytest.fixture(autouse=True)
async def _flush_rate_limits() -> None:  # type: ignore[misc]
    """Clear in-memory + Redis rate-limit stores between tests."""
    from presentation.api.auth_rate_limiter import _AUTH_MEM_STORE
    from presentation.api.rate_limiter import _PER_USER_MEM_STORE

    async def _flush() -> None:
        _AUTH_MEM_STORE._buckets.clear()
        _PER_USER_MEM_STORE._buckets.clear()
        try:
            from redis.asyncio import from_url as redis_from_url

            from config.settings import get_settings

            r = redis_from_url(get_settings().REDIS_URL)
            try:
                keys = [k async for k in r.scan_iter(match="ratelimit:*", count=200)]
                if keys:
                    await r.delete(*keys)
            finally:
                await r.aclose()
        except Exception:  # pragma: no cover — flush is best-effort
            pass

    await _flush()
    yield
    await _flush()


# ── Shared app / client fixtures ──────────────────────────────────────


@pytest.fixture
async def app() -> AsyncIterator[FastAPI]:
    """Boot the FastAPI app (with lifespan) for integration tests.

    Yields the FastAPI *instance* (not ``manager.app``): ``LifespanManager``
    replaces ``manager.app`` with its ASGI ``state_middleware`` wrapper (a plain
    function), which lacks ``.state`` — tests that wire the DI container via
    ``app.state.deps`` need the real instance.  ``ASGITransport`` accepts either,
    so the ``client`` fixture keeps working unchanged.
    """
    from presentation.api.app import create_app

    app_instance = create_app()
    async with LifespanManager(app_instance):
        yield app_instance


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """HTTPX ``AsyncClient`` wired to the ASGI app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ── Headless registration + login helper ──────────────────────────────


async def _fetch_verification_code(redis: object, email: str) -> str | None:
    """Read the verification code from the Redis token store (if any).

    When SMTP is not configured the app auto-verifies email and writes no
    code, so a missing code means the account is already verified.
    """
    pattern = f"token:verify:{email}:*"
    async for key in redis.scan_iter(match=pattern, count=100):  # type: ignore[union-attr]
        raw = key if isinstance(key, str) else str(key)
        return raw.rsplit(":", 1)[-1]
    return None


@pytest.fixture
async def register_user_and_login(client: AsyncClient) -> AsyncIterator[object]:
    """Return a coroutine that registers a user and logs in.

    Verifies email first when a verification code exists in Redis (SMTP
    configured); otherwise the app auto-verifies and login proceeds directly.

    Returns a dict with ``user_id``, ``tenant_id``, ``access_token``.
    """

    async def _register(
        *,
        email: str,
        password: str = "testpassword123",
        name: str = "Integration User",
        tenant_name: str | None = None,
    ) -> dict[str, str]:
        import uuid

        from redis.asyncio import from_url as redis_from_url

        from config.settings import get_settings

        # Unique tenant per registration avoids slug-dedup retries and keeps
        # every login scoped to its own tenant.
        resolved_tenant = tenant_name or f"Integration Org {uuid.uuid4().hex[:8]}"

        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": password,
                "name": name,
                "tenant_name": resolved_tenant,
            },
        )
        assert reg.status_code in (200, 201), f"register failed: {reg.status_code} {reg.text}"
        reg_body = reg.json()

        r = redis_from_url(get_settings().REDIS_URL)
        try:
            code = await _fetch_verification_code(r, email)
        finally:
            await r.aclose()

        if code:
            ver = await client.post(
                "/api/v1/auth/verify-email",
                json={"email": email, "code": code},
            )
            assert ver.status_code == 200, f"verify-email failed: {ver.status_code} {ver.text}"

        login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert login.status_code == 200, f"login failed: {login.status_code} {login.text}"
        tok = login.json()
        if tok.get("requires_2fa"):
            pytest.skip("2FA enabled unexpectedly in test stack")

        return {
            "user_id": str(reg_body["user_id"]),
            "tenant_id": str(reg_body["tenant_id"]),
            "access_token": tok["access_token"],
        }

    yield _register  # type: ignore[misc]
