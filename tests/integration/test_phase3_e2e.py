"""Phase 3 end-to-end integration test.

SAAS TRANSFORMATION — Phase 3, S17.1
─────────────────────────────────────
E2E: Register → verify email → tiers → search → health.

Requires a live Postgres + Redis stack.  Run with::

    pytest tests/integration/test_phase3_e2e.py -m integration --asyncio-mode=auto
"""

from __future__ import annotations

import uuid

import pytest


@pytest.mark.e2e
async def test_full_e2e_flow(client, register_user_and_login) -> None:
    """Register, verify email, list tiers, search, and hit health endpoints."""
    unique = uuid.uuid4().hex[:8]
    email = f"e2e-{unique}@example.com"
    acc = await register_user_and_login(
        email=email,
        name="E2E Test User",
        tenant_name=f"E2E Org {unique}",
    )
    assert acc["user_id"]
    assert acc["tenant_id"]

    # Billing tiers
    tiers_resp = await client.get("/api/v1/billing/tiers")
    assert tiers_resp.status_code == 200
    tiers = tiers_resp.json()
    tier_names = {t["tier"] for t in tiers}
    assert "FREE" in tier_names
    assert "BASIC" in tier_names or "PRO" in tier_names

    # Search
    search_resp = await client.get("/api/v1/books/search?q=test")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert "results" in body and "total" in body

    # Health
    assert (await client.get("/health")).status_code == 200
    assert (await client.get("/health/ready")).status_code in (200, 503)


@pytest.mark.e2e
async def test_anonymous_search(client) -> None:
    """Unauthenticated users can search and browse books."""
    resp = await client.get("/api/v1/books/search?q=arabic")
    assert resp.status_code == 200


@pytest.mark.e2e
async def test_billing_tiers_public(client) -> None:
    """Tier listing is public (no auth required)."""
    resp = await client.get("/api/v1/billing/tiers")
    assert resp.status_code == 200
    tiers = resp.json()
    tier_names = {t["tier"] for t in tiers}
    assert "FREE" in tier_names
    assert "BASIC" in tier_names or "PRO" in tier_names
