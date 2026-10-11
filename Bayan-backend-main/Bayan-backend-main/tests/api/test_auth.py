"""Tests for presentation/api/auth.py — API authentication dependencies.

BAYAN AUTH MIGRATION — Phase 12
────────────────────────────────
Updated for JWT-based auth. The legacy ``get_current_user`` (X-User-Id header)
has been replaced; tests now validate the JWT Bearer-token delegation wrapper.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException, status

from presentation.api.auth import _expected_admin_key, get_current_user, require_admin
from shared.ids import UserId


class TestExpectedAdminKey:
    """Tests for _expected_admin_key."""

    def test_returns_none_when_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ADMIN_API_KEY", raising=False)
        from unittest.mock import MagicMock

        fake = MagicMock()
        fake.ADMIN_API_KEY = None
        monkeypatch.setattr("presentation.api.auth.get_settings", lambda: fake)
        assert _expected_admin_key() is None

    def test_returns_key_when_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ADMIN_API_KEY", "supersecret")
        assert _expected_admin_key() == "supersecret"

    def test_strips_whitespace(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ADMIN_API_KEY", "  mykey  ")
        assert _expected_admin_key() == "mykey"


class TestRequireAdmin:
    """Tests for require_admin dependency."""

    async def test_missing_key_503(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ADMIN_API_KEY", raising=False)
        from unittest.mock import MagicMock

        fake = MagicMock()
        fake.ADMIN_API_KEY = None
        monkeypatch.setattr("presentation.api.auth.get_settings", lambda: fake)
        with pytest.raises(HTTPException) as exc:
            await require_admin(x_admin_key="anything", authorization=None)
        assert exc.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    async def test_wrong_key_401(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ADMIN_API_KEY", "expected")
        with pytest.raises(HTTPException) as exc:
            await require_admin(x_admin_key="wrong", authorization=None)
        assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_valid_key_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ADMIN_API_KEY", "valid-key")
        await require_admin(x_admin_key="valid-key", authorization=None)

    async def test_bearer_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ADMIN_API_KEY", "bearer-key")
        await require_admin(
            x_admin_key=None,
            authorization="Bearer bearer-key",
        )

    async def test_bearer_wrong_scheme_ignored(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ADMIN_API_KEY", "admin-key")
        with pytest.raises(HTTPException):
            await require_admin(
                x_admin_key=None,
                authorization="Basic admin-key",
            )


class TestGetCurrentUser:
    """Tests for the backward-compatible get_current_user wrapper.

    The function delegates to ``auth_deps.get_current_user`` (JWT Bearer).
    These tests verify the passthrough works — full JWT validation tests
    live in ``test_auth_deps.py``.
    """

    async def test_delegates_to_jwt_auth(self) -> None:
        """When called with a valid UserId (from Depends), pass through."""
        uid = await get_current_user(current_user=UserId("42"))
        assert str(uid) == "42"
