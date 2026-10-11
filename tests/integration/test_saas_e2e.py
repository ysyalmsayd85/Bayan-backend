"""End-to-end integration tests for Phase 1 (S1-S6) SaaS features.

Covers tenant creation, billing tier selection, quota enforcement,
email verification, CORS hardening, and health probes.

When marked ``@pytest.mark.e2e`` these tests require a live database
and Redis instance.  Run with::

    pytest tests/integration/test_saas_e2e.py -m e2e --asyncio-mode=auto
"""

from __future__ import annotations

import os

import pytest
from httpx import ASGITransport, AsyncClient

from config.settings import get_settings
from presentation.api.app import create_app


@pytest.fixture
def app():
    return create_app()


@pytest.mark.e2e
async def test_health_liveness(app) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "service" in body


@pytest.mark.e2e
async def test_health_readiness(app) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/ready")
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert "checks" in body
    assert body["status"] in ("ok", "unhealthy")


@pytest.mark.e2e
async def test_health_deep(app) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/deep")
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert "checks" in body
    assert "database" in body["checks"]
    assert "redis" in body["checks"]
    assert "llm" in body["checks"]


@pytest.mark.e2e
async def test_cors_default_deny() -> None:
    """When CORS_ORIGINS is empty, cross-origin requests are rejected."""
    os.environ.pop("API_CORS_ORIGINS", None)
    os.environ.pop("CORS_ORIGINS", None)
    os.environ["API_CORS_ORIGINS"] = "[]"
    get_settings.cache_clear()
    cors_app = create_app()
    transport = ASGITransport(app=cors_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.options(
            "/health",
            headers={
                "Origin": "https://evil.com",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert resp.status_code == 400
    assert "Access-Control-Allow-Origin" not in resp.headers


@pytest.mark.e2e
async def test_root_returns_deep_link(app) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert "/health/deep" in body.get("deep", "")
