"""Tests for Phase 1.5 — Current user & sessions (D13).

GET    /users/me              — authenticated user profile
DELETE /sessions/{session_id} — revoke single (ownership check)
DELETE /sessions              — revoke all
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.user import User
from domain.entities.user_session import UserSession
from domain.value_objects.user_status import UserStatus
from presentation.api.auth_deps import get_current_user
from presentation.api.routers.session_router import get_session_repo
from presentation.api.routers.session_router import router as session_router
from presentation.api.routers.users_router import (
    UserMeOut,
    get_user_repo,
)
from presentation.api.routers.users_router import (
    router as users_router,
)
from presentation.api.session_schema import SessionRevokeAllOut
from shared.errors import AppError
from shared.ids import SessionId, UserId
from shared.result import Err, Ok
from shared.time_utils import utc_now
from tests.conftest import DEFAULT_TEST_TENANT

_TEST_USER_ID = UserId("550e8400e29b41d4a716446655440000")
_OTHER_USER_ID = UserId("660e8400e29b41d4a716446655440001")


# ── Schemas ──────────────────────────────────────────────────────────────


class TestUserMeOut:
    def test_with_all_fields(self) -> None:
        out = UserMeOut(
            id="usr_1",
            email="test@test.com",
            display_name="Test User",
            status="active",
            tenant_id="tnt_1",
            email_verified=True,
            created_at="2025-01-15T10:30:00",
        )
        assert out.id == "usr_1"
        assert out.email == "test@test.com"
        assert out.email_verified is True
        assert out.status == "active"

    def test_minimal(self) -> None:
        out = UserMeOut(id="usr_2", status="unverified", tenant_id="tnt_1")
        assert out.email is None
        assert out.display_name == ""
        assert out.email_verified is False

    def test_serialization(self) -> None:
        out = UserMeOut(id="usr_3", status="pending_deletion", tenant_id="tnt_1")
        data = out.model_dump()
        assert data["status"] == "pending_deletion"


class TestSessionRevokeAllOut:
    def test_creation(self) -> None:
        out = SessionRevokeAllOut(revoked_count=5)
        assert out.revoked_count == 5

    def test_serialization(self) -> None:
        out = SessionRevokeAllOut(revoked_count=0)
        assert out.model_dump() == {"revoked_count": 0}


# ── Helpers ──────────────────────────────────────────────────────────────


def _make_user(
    user_id: UserId = _TEST_USER_ID,
    status: UserStatus = UserStatus.ACTIVE,
) -> User:
    return User(
        tenant_id=DEFAULT_TEST_TENANT,
        id=user_id,
        email="user@example.com",
        display_name="Test User",
        status=status,
        email_verified=True,
    )


def _make_session(
    session_id: str = "sess_001",
    user_id: UserId = _TEST_USER_ID,
) -> UserSession:
    now = utc_now()
    return UserSession(
        tenant_id=DEFAULT_TEST_TENANT,
        id=SessionId(session_id),
        user_id=user_id,
        refresh_token_hash="abc123",
        issued_at=now,
        expires_at=now + timedelta(days=30),
        ip_address="127.0.0.1",
        user_agent="pytest",
    )


# ── Fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture
def mock_user_repo() -> AsyncMock:
    return AsyncMock(spec=UserRepo)


@pytest.fixture
def mock_session_repo() -> AsyncMock:
    return AsyncMock(spec=SessionRepo)


@pytest.fixture
def app(
    mock_user_repo: AsyncMock,
    mock_session_repo: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(users_router)
    app.include_router(session_router)

    app.dependency_overrides[get_current_user] = lambda: _TEST_USER_ID
    app.dependency_overrides[get_user_repo] = lambda: mock_user_repo
    app.dependency_overrides[get_session_repo] = lambda: mock_session_repo
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


# ── GET /users/me ────────────────────────────────────────────────────────


class TestGetUsersMe:
    def test_returns_profile(self, client: TestClient, mock_user_repo: AsyncMock) -> None:
        mock_user_repo.get_by_id.return_value = Ok(_make_user())

        resp = client.get("/users/me")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == str(_TEST_USER_ID)
        assert data["email"] == "user@example.com"
        assert data["display_name"] == "Test User"
        assert data["status"] == "active"
        assert data["email_verified"] is True

    def test_not_found(self, client: TestClient, mock_user_repo: AsyncMock) -> None:
        mock_user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        resp = client.get("/users/me")
        assert resp.status_code == 404

    def test_repo_unavailable(self, client: TestClient, mock_user_repo: AsyncMock) -> None:
        mock_user_repo.get_by_id.return_value = Err(AppError.UNAVAILABLE)

        resp = client.get("/users/me")
        assert resp.status_code == 503


# ── DELETE /sessions/{session_id} ────────────────────────────────────────


class TestDeleteSession:
    def test_revokes_own_session(self, client: TestClient, mock_session_repo: AsyncMock) -> None:
        session = _make_session()
        mock_session_repo.get_by_id.return_value = Ok(session)
        mock_session_repo.save.return_value = Ok(None)

        resp = client.delete("/sessions/sess_001")
        assert resp.status_code == 200
        assert resp.json() == {"was_revoked": True}

    def test_other_users_session_returns_403(self, client: TestClient, mock_session_repo: AsyncMock) -> None:
        other_session = _make_session(user_id=_OTHER_USER_ID)
        mock_session_repo.get_by_id.return_value = Ok(other_session)

        resp = client.delete("/sessions/sess_002")
        assert resp.status_code == 403

    def test_not_found(self, client: TestClient, mock_session_repo: AsyncMock) -> None:
        mock_session_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        resp = client.delete("/sessions/nonexistent")
        assert resp.status_code == 404


# ── DELETE /sessions ─────────────────────────────────────────────────────


class TestDeleteAllSessions:
    def test_revokes_all(self, client: TestClient, mock_session_repo: AsyncMock) -> None:
        mock_session_repo.revoke_all_for_user.return_value = Ok(3)

        resp = client.delete("/sessions")
        assert resp.status_code == 200
        assert resp.json() == {"revoked_count": 3}

    def test_repo_error(self, client: TestClient, mock_session_repo: AsyncMock) -> None:
        mock_session_repo.revoke_all_for_user.return_value = Err(AppError.UNAVAILABLE)

        resp = client.delete("/sessions")
        assert resp.status_code == 503
