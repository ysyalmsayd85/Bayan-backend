"""Tests for Stage 3.5 — GET /users/me/2fa/status.

Contract: returns ``{enabled, method, backup_codes_remaining, confirmed_at}``
for the authenticated user.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.repositories.recovery_code_repo import RecoveryCodeRepo
from application.ports.repositories.totp_repo import TotpRepo
from domain.entities.recovery_code import RecoveryCode
from domain.entities.user_totp import UserTotp
from presentation.api.auth_deps import get_current_user
from presentation.api.routers.users_router import get_recovery_code_repo, get_totp_repo
from presentation.api.routers.users_router import router as users_router
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

_TEST_USER_ID = UserId("550e8400e29b41d4a716446655440000")


@pytest.fixture
def mock_totp_repo() -> AsyncMock:
    return AsyncMock(spec=TotpRepo)


@pytest.fixture
def mock_recovery_code_repo() -> AsyncMock:
    return AsyncMock(spec=RecoveryCodeRepo)


@pytest.fixture
def app(
    mock_totp_repo: AsyncMock,
    mock_recovery_code_repo: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(users_router)

    app.dependency_overrides[get_current_user] = lambda: _TEST_USER_ID
    app.dependency_overrides[get_totp_repo] = lambda: mock_totp_repo
    app.dependency_overrides[get_recovery_code_repo] = lambda: mock_recovery_code_repo
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestGet2faStatus:
    def test_not_enabled(
        self,
        client: TestClient,
        mock_totp_repo: AsyncMock,
    ) -> None:
        mock_totp_repo.get_by_user_id.return_value = Ok(None)

        resp = client.get("/users/me/2fa/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["enabled"] is False
        assert data["method"] == "none"
        assert data["backup_codes_remaining"] == 0
        assert data["confirmed_at"] is None

    def test_enabled_counts_backup_codes(
        self,
        client: TestClient,
        mock_totp_repo: AsyncMock,
        mock_recovery_code_repo: AsyncMock,
    ) -> None:
        totp = UserTotp(
            user_id=_TEST_USER_ID,
            secret_encrypted="encrypted-secret",
            enabled=True,
        )
        mock_totp_repo.get_by_user_id.return_value = Ok(totp)
        mock_recovery_code_repo.get_unused_by_user_id.return_value = Ok(
            [RecoveryCode(id="r1", user_id=_TEST_USER_ID, code_hash="h1")]
        )

        resp = client.get("/users/me/2fa/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["enabled"] is True
        assert data["method"] == "totp"
        assert data["backup_codes_remaining"] == 1

        mock_recovery_code_repo.get_unused_by_user_id.assert_awaited_once_with(_TEST_USER_ID)

    def test_totp_repo_unavailable(self, client: TestClient, mock_totp_repo: AsyncMock) -> None:
        mock_totp_repo.get_by_user_id.return_value = Err(AppError.UNAVAILABLE)

        resp = client.get("/users/me/2fa/status")
        assert resp.status_code == 503

    def test_recovery_repo_unavailable(
        self,
        client: TestClient,
        mock_totp_repo: AsyncMock,
        mock_recovery_code_repo: AsyncMock,
    ) -> None:
        totp = UserTotp(
            user_id=_TEST_USER_ID,
            secret_encrypted="encrypted-secret",
            enabled=True,
        )
        mock_totp_repo.get_by_user_id.return_value = Ok(totp)
        mock_recovery_code_repo.get_unused_by_user_id.return_value = Err(AppError.UNAVAILABLE)

        resp = client.get("/users/me/2fa/status")
        assert resp.status_code == 503
