"""Tests for presentation/api/auth_schema.py — auth Pydantic schemas.

BAYAN AUTH MIGRATION — Phase 12
"""

from __future__ import annotations

from presentation.api.auth_schema import (
    LoginGoogleIn,
    LoginTelegramIn,
    LogoutIn,
    LogoutOut,
    RefreshTokenIn,
    TokenOut,
)


class TestAuthSchemas:
    def test_telegram_login_in(self) -> None:
        body = LoginTelegramIn(auth_data={"id": "12345", "hash": "abc123"})
        assert body.auth_data["id"] == "12345"
        assert body.ip_address is None

    def test_google_login_in(self) -> None:
        body = LoginGoogleIn(id_token="google_jwt_token")
        assert body.id_token == "google_jwt_token"
        assert body.ip_address is None

    def test_refresh_token_in(self) -> None:
        body = RefreshTokenIn(refresh_token="rt_abc")
        assert body.refresh_token == "rt_abc"

    def test_logout_in(self) -> None:
        body = LogoutIn(refresh_token="rt_abc")
        assert body.refresh_token == "rt_abc"

    def test_token_out(self) -> None:
        resp = TokenOut(
            access_token="eyJ...",
            refresh_token="rt_...",
            user_id="550e8400-e29b-41d4-a716-446655440000",
            expires_in=900,
            tenant_id="tenant_123",
        )
        assert resp.access_token == "eyJ..."
        assert resp.token_type == "bearer"
        assert resp.user_id == "550e8400-e29b-41d4-a716-446655440000"
        assert resp.expires_in == 900
        assert resp.tenant_id == "tenant_123"
        assert resp.is_new_user is False

    def test_logout_out(self) -> None:
        resp = LogoutOut(was_revoked=True)
        assert resp.was_revoked is True
