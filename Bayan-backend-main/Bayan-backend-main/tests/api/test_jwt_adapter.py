"""Tests for infrastructure/adapters/jwt_adapter.py — JWT signing + verification.

BAYAN AUTH MIGRATION — Phase 12
"""

from __future__ import annotations

import uuid

import pytest

from infrastructure.adapters.jwt_adapter import JwtAdapter
from shared.errors import TokenExpiredError, TokenInvalidError
from shared.ids import UserId


@pytest.fixture
def adapter() -> JwtAdapter:
    return JwtAdapter(
        secret_key="a" * 32,  # minimum 32 bytes
        algorithm="HS256",
        access_token_expire_minutes=15,
    )


class TestJwtAdapter:
    """Tests for JwtAdapter — sign and verify access tokens."""

    async def test_sign_and_verify(self, adapter: JwtAdapter) -> None:
        user_id = UserId("42")
        session_id = uuid.uuid4().hex
        token = await adapter.sign_access_token(user_id, session_id)
        assert isinstance(token, str)
        assert token.count(".") == 2  # header.payload.signature

        claims = await adapter.verify_access_token(token)
        assert claims.sub == str(user_id)
        assert claims.session_id == session_id

    async def test_verify_expired_token(self, adapter: JwtAdapter) -> None:
        adapter._access_token_expire_seconds = -1  # force expiry
        token = await adapter.sign_access_token(UserId("1"), "sess")
        with pytest.raises(TokenExpiredError):
            await adapter.verify_access_token(token)

    async def test_verify_invalid_signature(self, adapter: JwtAdapter) -> None:
        with pytest.raises(TokenInvalidError):
            await adapter.verify_access_token("eyJ.eyJ.tampered")

    async def test_verify_malformed_token(self, adapter: JwtAdapter) -> None:
        with pytest.raises(TokenInvalidError):
            await adapter.verify_access_token("not-a-jwt")

    async def test_short_secret_key_raises(self) -> None:
        with pytest.raises(ValueError, match="at least 32 bytes"):
            JwtAdapter(secret_key="short", algorithm="HS256")

    async def test_sign_with_scopes(self, adapter: JwtAdapter) -> None:
        token = await adapter.sign_access_token(
            UserId("1"),
            "sess_1",
            scopes=["book:read", "book:write"],
        )
        claims = await adapter.verify_access_token(token)
        assert claims.scopes == ["book:read", "book:write"]

    async def test_verify_wrong_key(self) -> None:
        signer = JwtAdapter(secret_key="b" * 32, access_token_expire_minutes=15)
        verifier = JwtAdapter(secret_key="c" * 32, access_token_expire_minutes=15)
        token = await signer.sign_access_token(UserId("1"), "sess")
        with pytest.raises(TokenInvalidError):
            await verifier.verify_access_token(token)
