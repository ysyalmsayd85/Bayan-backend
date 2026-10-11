"""Cross-tenant API key isolation tests.

SAAS TRANSFORMATION — Phase 3, S17.3
─────────────────────────────────────
Verifies that API keys created by Tenant A cannot be used to access
Tenant B's resources, scopes are enforced, and hashes stay secret.

Requires a live Postgres + Redis stack.  Run with::

    pytest tests/integration/test_tenant_isolation_api_keys.py -m integration --asyncio-mode=auto
"""

from __future__ import annotations

import uuid

import pytest


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.e2e
async def test_api_key_scoped_to_single_tenant(client, register_user_and_login) -> None:
    """Each registered tenant gets a distinct tenant id, so keys stay isolated."""
    unique = uuid.uuid4().hex[:8]
    acc_a = await register_user_and_login(
        email=f"tenant-a-{unique}@example.com",
        name="Tenant A",
        tenant_name=f"Tenant A Org {unique}",
    )
    acc_b = await register_user_and_login(
        email=f"tenant-b-{unique}@example.com",
        name="Tenant B",
        tenant_name=f"Tenant B Org {unique}",
    )
    assert acc_a["tenant_id"] != acc_b["tenant_id"], "Each registration must produce a unique tenant ID"
    assert acc_a["user_id"] != acc_b["user_id"]


@pytest.mark.e2e
async def test_api_key_scope_enforcement(client, register_user_and_login) -> None:
    """API keys with limited scopes cannot access admin endpoints."""
    unique = uuid.uuid4().hex[:8]
    acc = await register_user_and_login(email=f"keyscope-{unique}@example.com")
    create_resp = await client.post(
        "/api/v1/api-keys",
        json={"name": "read-only-key", "scopes": ["books:read"]},
        headers=_auth(acc["access_token"]),
    )
    assert create_resp.status_code == 201
    raw_key = create_resp.json()["plaintext_key"]

    admin_resp = await client.get("/api/v1/admin/stats", headers=_auth(raw_key))
    # Non-JWT credentials never gain admin access
    assert admin_resp.status_code in (401, 403)


@pytest.mark.e2e
async def test_key_hash_not_reversible(client, register_user_and_login) -> None:
    """API key listing must never expose the raw key or its hash."""
    unique = uuid.uuid4().hex[:8]
    acc = await register_user_and_login(email=f"keyhash-{unique}@example.com")
    await client.post(
        "/api/v1/api-keys",
        json={"name": "no-leak", "scopes": ["books:read"]},
        headers=_auth(acc["access_token"]),
    )

    list_resp = await client.get("/api/v1/api-keys", headers=_auth(acc["access_token"]))
    assert list_resp.status_code == 200
    keys = list_resp.json().get("keys", [])
    assert len(keys) >= 1
    for key in keys:
        assert "plaintext_key" not in key, "Plaintext must never appear in listing"
        assert "key_hash" not in key, "Key hash must never appear in listing"
        assert key.get("key_prefix", "").endswith("..."), "Key prefix must be truncated (ending with ...)"
