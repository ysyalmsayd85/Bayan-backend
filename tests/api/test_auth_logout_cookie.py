"""Endpoint-level R6 tests: cookie-mode logout actually revokes.

Proves the R2Phase fix end-to-end through ``auth_router``:

  - the ``bayan_refresh`` httpOnly cookie is delivered to ``/auth/logout``
    (its path is ``/``, not ``/auth/refresh``), so the handler can revoke the
    session it identifies;
  - the access JWT's ``jti`` is blacklisted regardless of cookie delivery, so
    the 15-minute access window is closed immediately;
  - when the refresh cookie is absent, logout falls back to revoking *all*
    sessions for the authenticated user;
  - ``bayan_session`` and ``bayan_refresh`` response cookies are cleared.
"""

from __future__ import annotations

import importlib
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.logout_use_case import LogoutUseCase
from domain.entities.user_session import UserSession
from shared.errors import AppError
from shared.ids import SessionId, TenantId, UserId
from shared.result import Err, Ok
from shared.time_utils import utc_now

auth_router_module = importlib.import_module("presentation.api.routers.auth_router")
auth_router = auth_router_module.router
auth_deps_module = importlib.import_module("presentation.api.auth_deps")

TEST_USER = "00000000-0000-4000-8000-000000000001"


def _make_session(session_id: str = "sess-cookie") -> UserSession:
    now = utc_now()
    return UserSession(
        id=SessionId(session_id),
        user_id=UserId(TEST_USER),
        tenant_id=TenantId("00000000000000000000000000000000"),
        refresh_token_hash="hash",
        issued_at=now,
        expires_at=now,
    )


class _FakeContainer:
    """Resolve the export-data deps (not used here, kept for parity)."""

    def __init__(self) -> None:
        pass

    def resolve(self, key: object) -> object:
        raise KeyError(f"No such dependency: {key!r}")


@pytest.fixture
def token_blacklist() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def session_repo() -> AsyncMock:
    repo = AsyncMock()
    repo.get_by_id.return_value = Ok(_make_session())
    repo.save.return_value = Ok(None)
    return repo


@pytest.fixture
def jwt_port() -> AsyncMock:
    port = AsyncMock()
    port.verify_refresh_token.return_value = Mock(sid="sess-cookie")
    access_claims = Mock()
    access_claims.jti = "jti-cookie-logout"
    access_claims.exp = time.time() + 900  # 15-min access window
    port.verify_access_token.return_value = access_claims
    return port


@pytest.fixture(autouse=True)
def _cors_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
    from config.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _build_app(
    session_repo: AsyncMock,
    jwt_port: AsyncMock,
    token_blacklist: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router)

    login_uc = AsyncMock()
    login_uc.return_value = Ok(
        SimpleNamespace(
            access_token="access.jwt.token",
            refresh_token="refresh.jwt.token",
            user_id=TEST_USER,
            expires_in=900,
            tenant_id=None,
            is_new_user=False,
        )
    )
    logout_uc = LogoutUseCase(
        session_repo=session_repo,
        jwt_port=jwt_port,
        token_blacklist=token_blacklist,
    )
    app.dependency_overrides[auth_router_module.get_login_with_telegram_use_case] = lambda: login_uc
    app.dependency_overrides[auth_router_module.get_logout_use_case] = lambda: logout_uc
    app.dependency_overrides[auth_deps_module.get_current_user] = lambda: UserId(TEST_USER)
    return app


class TestCookieModeLogout:
    def test_logout_revokes_session_and_blacklists_jti(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """R6: with the refresh cookie delivered, the session is revoked and
        the access JWT's jti is blacklisted; both cookies are cleared."""
        client = TestClient(_build_app(session_repo, jwt_port, token_blacklist))

        login = client.post("/auth/telegram", json={"auth_data": {"id": "1"}})
        assert login.status_code == 200
        assert any("bayan_refresh" in c for c in login.headers.get_list("set-cookie"))

        logout = client.post(
            "/auth/logout",
            headers={
                "Authorization": "Bearer access.jwt.token",
                "Origin": "https://app.example.com",
            },
        )
        assert logout.status_code == 200
        body = logout.json()
        assert body["was_revoked"] is True

        # The refresh token cookie reached the handler, so the session was
        # revoked via the specific session-lookup path.
        jwt_port.verify_refresh_token.assert_awaited_once()
        session_repo.get_by_id.assert_awaited_once()
        session_repo.save.assert_awaited_once()

        # Access JWT blacklist contains the jti.
        token_blacklist.setex.assert_awaited_once()
        key, _value, _ttl = token_blacklist.setex.await_args.args
        assert key == "blacklist:jti-cookie-logout"

        # Both auth cookies are cleared (Max-Age=0) on logout.
        for cookie_name in ("bayan_session", "bayan_refresh"):
            assert any(
                c.startswith(f"{cookie_name}=") and "Max-Age=0" in c for c in logout.headers.get_list("set-cookie")
            ), f"{cookie_name} should be cleared"

    def test_logout_fallback_revokes_all_sessions(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """R6: a logout that receives no refresh cookie falls back to revoking
        every session for the authenticated user."""
        session_repo.revoke_all_for_user.return_value = Ok(3)
        client = TestClient(_build_app(session_repo, jwt_port, token_blacklist))

        logout = client.post(
            "/auth/logout",
            headers={
                "Authorization": "Bearer access.jwt.token",
                "Origin": "https://app.example.com",
            },
        )
        assert logout.status_code == 200
        body = logout.json()
        assert body["was_revoked"] is True

        jwt_port.verify_refresh_token.assert_not_awaited()
        session_repo.revoke_all_for_user.assert_awaited_once_with(UserId(TEST_USER))

        # JTI blacklisted even in the cookie-less fallback.
        token_blacklist.setex.assert_awaited_once()
        key, _value, _ttl = token_blacklist.setex.await_args.args
        assert key == "blacklist:jti-cookie-logout"

    def test_logout_repo_failure_surfaces_error(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """R6: a storage failure on the fallback path returns a 500 error."""
        session_repo.revoke_all_for_user.return_value = Err(AppError.UNAVAILABLE)
        client = TestClient(_build_app(session_repo, jwt_port, token_blacklist))

        resp = client.post(
            "/auth/logout",
            headers={"Authorization": "Bearer access.jwt.token"},
        )
        assert resp.status_code == 503
