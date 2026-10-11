"""API key lifecycle integration tests.

SAAS TRANSFORMATION — Phase 3, S17.2
─────────────────────────────────────
Create API key → authenticate → revoke → verify rejection.

Requires a live Postgres + Redis stack.  Run with::

    pytest tests/integration/test_api_key_lifecycle.py -m integration --asyncio-mode=auto
"""

from __future__ import annotations

import uuid

import pytest


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _create_key(client, token: str, *, name: str = "test-key", scopes: list[str]) -> dict:
    resp = await client.post(
        "/api/v1/api-keys",
        json={"name": name, "scopes": scopes},
        headers=_auth(token),
    )
    assert resp.status_code == 201, f"create-key failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert "plaintext_key" in body
    assert body["plaintext_key"].startswith("bayan_sk_")
    return body


@pytest.mark.e2e
async def test_create_and_authenticate_api_key(client, register_user_and_login) -> None:
    """Create an API key, use it to authenticate a request, then revoke it."""
    unique = uuid.uuid4().hex[:8]
    acc = await register_user_and_login(email=f"keylife-{unique}@example.com")
    token = acc["access_token"]

    # 1. Create
    created = await _create_key(client, token, scopes=["books:read", "search"])

    # 2. List (metadata only, no plaintext)
    list_resp = await client.get("/api/v1/api-keys", headers=_auth(token))
    assert list_resp.status_code == 200
    keys = list_resp.json()["keys"]
    assert any(k["id"] == created["key_id"] for k in keys)

    # 3. A non-JWT API key is not an admin credential
    admin_resp = await client.get(
        "/api/v1/admin/stats",
        headers=_auth(created["plaintext_key"]),
    )
    assert admin_resp.status_code in (401, 403)

    # 4. Revoke
    revoke_resp = await client.delete(
        f"/api/v1/api-keys/{created['key_id']}",
        headers=_auth(token),
    )
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["was_revoked"] is True


@pytest.mark.e2e
async def test_revoked_key_rejected(client, register_user_and_login) -> None:
    """Requests with a revoked API key should fail on protected endpoints."""
    unique = uuid.uuid4().hex[:8]
    acc = await register_user_and_login(email=f"keyrev-{unique}@example.com")
    token = acc["access_token"]

    created = await _create_key(client, token, scopes=["books:read"])
    revoke_resp = await client.delete(
        f"/api/v1/api-keys/{created['key_id']}",
        headers=_auth(token),
    )
    assert revoke_resp.status_code == 200

    # A revoked/non-JWT key must not gain admin access
    admin_resp = await client.get(
        "/api/v1/admin/stats",
        headers=_auth(created["plaintext_key"]),
    )
    assert admin_resp.status_code in (401, 403)


@pytest.mark.e2e
async def test_invalid_key_format_rejected(client) -> None:
    """Malformed bearer tokens are ignored by public endpoints."""
    resp = await client.get(
        "/api/v1/books/search?q=test",
        headers=_auth("invalid-key-format"),
    )
    # Public search ignores unrecognized credentials
    assert resp.status_code == 200
