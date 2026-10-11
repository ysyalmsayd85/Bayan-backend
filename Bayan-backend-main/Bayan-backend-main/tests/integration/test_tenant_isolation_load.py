"""Load-test skeleton for tenant isolation and quota enforcement.

These tests verify that concurrent requests from different tenants
do not interfere with each other's quota counters, rate limits, or
data visibility.

``@pytest.mark.load`` tests are **off by default** — they expect a
live database and Redis instance, and may take several seconds.  Run with::

    pytest tests/integration/test_tenant_isolation_load.py -m load --asyncio-mode=auto
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from config.settings import get_settings
from presentation.api.app import create_app

pytestmark = [pytest.mark.load]


@dataclass
class _SimulatedTenant:
    tenant_id: str
    tier: str


async def _fire_search_requests(
    tenant: _SimulatedTenant,
    count: int,
    app,
) -> list[int]:
    """Simulate *count* search requests from *tenant* against the API.

    Returns a list of HTTP status codes (200 = allowed, 429 = throttled).
    """
    transport = ASGITransport(app=app)
    statuses: list[int] = []
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(count):
            resp = await client.get(
                "/api/v1/books/search",
                params={"q": "test"},
                headers={"X-Tenant-Id": tenant.tenant_id},
            )
            statuses.append(resp.status_code)
    return statuses


@pytest.fixture
async def app() -> AsyncIterator[FastAPI]:
    app_instance = create_app()
    async with LifespanManager(app_instance):
        yield app_instance


@pytest.mark.load
@pytest.mark.xfail(reason="Requires seeded tenants with different tiers in DB")
async def test_concurrent_tenant_requests_do_not_interfere(app) -> None:
    """Tenant A exhausting its quota should not affect Tenant B's requests.

    Under the FREE tier each tenant has a limited search quota.  Tenant A
    should start getting 429s while Tenant B (PRO, higher or unlimited quota)
    should keep getting 200s throughout.
    """
    tenant_a = _SimulatedTenant(tenant_id="tenant-a", tier="FREE")
    tenant_b = _SimulatedTenant(tenant_id="tenant-b", tier="PRO")

    results = await asyncio.gather(
        _fire_search_requests(tenant_a, 10, app),
        _fire_search_requests(tenant_b, 10, app),
    )

    statuses_a, statuses_b = results
    assert isinstance(statuses_a, list)
    assert isinstance(statuses_b, list)

    statuses_a_429 = [s for s in statuses_a if s == 429]
    statuses_b_429 = [s for s in statuses_b if s == 429]

    assert len(statuses_a_429) > 0, f"Tenant A (FREE) should hit quota limits but got 0x429 (statuses: {statuses_a})"
    assert len(statuses_b_429) < len(statuses_b), (
        f"Tenant B (PRO) should hit quota less often than Tenant A "
        f"(got {len(statuses_b_429)}x429 out of {len(statuses_b)})"
    )


@pytest.mark.load
async def test_health_under_load(app) -> None:
    """Health endpoint stays responsive under concurrent load."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        tasks = [client.get("/health") for _ in range(20)]
        responses = await asyncio.gather(*tasks)

    for resp in responses:
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"


@pytest.mark.load
async def test_cors_still_hardened_under_concurrent_requests(app) -> None:
    """CORS headers remain correct even with many concurrent requests."""
    os.environ.pop("API_CORS_ORIGINS", None)
    os.environ.pop("CORS_ORIGINS", None)
    os.environ["API_CORS_ORIGINS"] = "[]"
    get_settings.cache_clear()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        tasks = [
            client.options(
                "/health",
                headers={
                    "Origin": "https://evil.com",
                    "Access-Control-Request-Method": "GET",
                },
            )
            for _ in range(10)
        ]
        responses = await asyncio.gather(*tasks)

    for resp in responses:
        assert resp.status_code == 400, f"Expected 400 when CORS_ORIGINS is empty, got {resp.status_code}"
        assert "Access-Control-Allow-Origin" not in resp.headers
