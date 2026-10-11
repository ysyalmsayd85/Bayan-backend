"""Tests for presentation/api/auth_deps.py — JWT-based auth dependencies.

BAYAN AUTH MIGRATION — Phase 12
────────────────────────────────
Tests ``get_current_user``, ``get_optional_user``, and ``require_active_session``
with mock JwtPort and RoleRepo.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from domain.entities.user_session import UserSession
from presentation.api.auth_deps import (
    get_current_user,
    get_optional_user,
    require_active_session,
)
from shared.errors import AppError, TokenExpiredError, TokenInvalidError
from shared.ids import SessionId, TenantId, UserId
from shared.result import Err, Ok
from shared.time_utils import utc_now


@pytest.fixture
def mock_request() -> MagicMock:
    """Return a request with state attributes for tenant propagation (M-006)."""
    req = MagicMock()
    req.state.tenant_id = None
    return req


@pytest.fixture
def mock_jwt_port() -> MagicMock:
    port = MagicMock()
    port.verify_access_token = AsyncMock()
    return port


@pytest.fixture
def mock_role_repo() -> MagicMock:
    return MagicMock()


class TestGetCurrentUser:
    """Tests for JWT-based get_current_user dependency."""

    async def test_missing_header_401(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        with pytest.raises(HTTPException) as exc:
            await get_current_user(
                mock_request,
                authorization=None,
                jwt_port=mock_jwt_port,
            )
        assert exc.value.status_code == 401

    async def test_empty_header_401(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        with pytest.raises(HTTPException) as exc:
            await get_current_user(
                mock_request,
                authorization="",
                jwt_port=mock_jwt_port,
            )
        assert exc.value.status_code == 401

    async def test_wrong_scheme_401(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        with pytest.raises(HTTPException) as exc:
            await get_current_user(
                mock_request,
                authorization="Basic dG9rZW4=",
                jwt_port=mock_jwt_port,
            )
        assert exc.value.status_code == 401

    async def test_invalid_token_401(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        mock_jwt_port.verify_access_token.side_effect = TokenInvalidError("bad token")
        with pytest.raises(HTTPException) as exc:
            await get_current_user(
                mock_request,
                authorization="Bearer invalid_token",
                jwt_port=mock_jwt_port,
            )
        assert exc.value.status_code == 401

    async def test_expired_token_401(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        mock_jwt_port.verify_access_token.side_effect = TokenExpiredError("expired")
        with pytest.raises(HTTPException) as exc:
            await get_current_user(
                mock_request,
                authorization="Bearer expired_token",
                jwt_port=mock_jwt_port,
            )
        assert exc.value.status_code == 401

    async def test_valid_token_returns_user_id(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        mock_jwt_port.verify_access_token.return_value = MagicMock(sub="42", tenant_id="tenant_a")
        uid = await get_current_user(
            mock_request,
            authorization="Bearer valid_token",
            jwt_port=mock_jwt_port,
        )
        assert str(uid) == "42"
        assert mock_request.state.tenant_id == "tenant_a"

    async def test_forwards_www_authenticate_headers(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        with pytest.raises(HTTPException) as exc:
            await get_current_user(
                mock_request,
                authorization=None,
                jwt_port=mock_jwt_port,
            )
        headers = exc.value.headers or {}
        assert headers.get("WWW-Authenticate") == "Bearer"


class TestGetOptionalUser:
    """Tests for get_optional_user dependency (never raises)."""

    async def test_no_header_returns_none(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        result = await get_optional_user(
            mock_request,
            authorization=None,
            jwt_port=mock_jwt_port,
        )
        assert result is None

    async def test_bad_scheme_returns_none(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        result = await get_optional_user(
            mock_request,
            authorization="Basic dG9rZW4=",
            jwt_port=mock_jwt_port,
        )
        assert result is None

    async def test_expired_token_returns_none(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        mock_jwt_port.verify_access_token.side_effect = TokenExpiredError("expired")
        result = await get_optional_user(
            mock_request,
            authorization="Bearer expired",
            jwt_port=mock_jwt_port,
        )
        assert result is None

    async def test_invalid_token_returns_none(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        mock_jwt_port.verify_access_token.side_effect = TokenInvalidError("bad")
        result = await get_optional_user(
            mock_request,
            authorization="Bearer bad",
            jwt_port=mock_jwt_port,
        )
        assert result is None

    async def test_valid_token_returns_user_id(self, mock_request: MagicMock, mock_jwt_port: MagicMock) -> None:
        mock_jwt_port.verify_access_token.return_value = MagicMock(sub="99", tenant_id=None)
        result = await get_optional_user(
            mock_request,
            authorization="Bearer good",
            jwt_port=mock_jwt_port,
        )
        assert str(result) == "99"


def _make_session(*, revoked: bool = False, expired: bool = False) -> UserSession:
    now = utc_now()
    return UserSession(
        tenant_id=TenantId("t1"),
        id=SessionId("sess-1"),
        user_id=UserId("1"),
        refresh_token_hash="hash",
        issued_at=now - timedelta(days=1),
        expires_at=now - timedelta(minutes=1) if expired else now + timedelta(days=1),
        revoked_at=now if revoked else None,
    )


class TestRequireActiveSession:
    """Tests for require_active_session dependency (R23)."""

    @pytest.fixture
    def mock_session_repo(self) -> MagicMock:
        repo = MagicMock()
        repo.get_by_id = AsyncMock()
        return repo

    def _request_with_session(self, mock_request: MagicMock, session_id: str = "sess-1") -> MagicMock:
        mock_request.state.jwt_claims = MagicMock(session_id=session_id)
        return mock_request

    async def test_passes_through_active_session(self, mock_request: MagicMock, mock_session_repo: MagicMock) -> None:
        self._request_with_session(mock_request)
        mock_session_repo.get_by_id.return_value = Ok(_make_session())

        uid = await require_active_session(
            request=mock_request,
            current_user=UserId("1"),
            session_repo=mock_session_repo,
        )
        assert str(uid) == "1"

    async def test_revoked_session_401(self, mock_request: MagicMock, mock_session_repo: MagicMock) -> None:
        self._request_with_session(mock_request)
        mock_session_repo.get_by_id.return_value = Ok(_make_session(revoked=True))

        with pytest.raises(HTTPException) as exc:
            await require_active_session(
                request=mock_request,
                current_user=UserId("1"),
                session_repo=mock_session_repo,
            )
        assert exc.value.status_code == 401
        assert exc.value.detail["code"] == "SESSION_REVOKED"

    async def test_expired_session_401(self, mock_request: MagicMock, mock_session_repo: MagicMock) -> None:
        self._request_with_session(mock_request)
        mock_session_repo.get_by_id.return_value = Ok(_make_session(expired=True))

        with pytest.raises(HTTPException) as exc:
            await require_active_session(
                request=mock_request,
                current_user=UserId("1"),
                session_repo=mock_session_repo,
            )
        assert exc.value.status_code == 401

    async def test_missing_session_401(self, mock_request: MagicMock, mock_session_repo: MagicMock) -> None:
        self._request_with_session(mock_request)
        mock_session_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        with pytest.raises(HTTPException) as exc:
            await require_active_session(
                request=mock_request,
                current_user=UserId("1"),
                session_repo=mock_session_repo,
            )
        assert exc.value.status_code == 401

    async def test_store_unavailable_503(self, mock_request: MagicMock, mock_session_repo: MagicMock) -> None:
        self._request_with_session(mock_request)
        mock_session_repo.get_by_id.return_value = Err(AppError.UNAVAILABLE)

        with pytest.raises(HTTPException) as exc:
            await require_active_session(
                request=mock_request,
                current_user=UserId("1"),
                session_repo=mock_session_repo,
            )
        assert exc.value.status_code == 503

    async def test_passthrough_without_claims(self, mock_request: MagicMock, mock_session_repo: MagicMock) -> None:
        mock_request.state.jwt_claims = None

        uid = await require_active_session(
            request=mock_request,
            current_user=UserId("1"),
            session_repo=mock_session_repo,
        )
        assert str(uid) == "1"
        mock_session_repo.get_by_id.assert_not_awaited()
