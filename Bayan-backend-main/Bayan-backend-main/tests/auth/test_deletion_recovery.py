"""Tests for account deletion and recovery — soft-delete + restore.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.B
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.auth.request_account_deletion_use_case import (
    RequestAccountDeletionInput,
    RequestAccountDeletionUseCase,
)
from application.use_cases.auth.restore_account_use_case import (
    RestoreAccountInput,
    RestoreAccountUseCase,
)
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import UserId, mk_user_id
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT


def _make_user(
    user_id: UserId | None = None,
    status: UserStatus = UserStatus.ACTIVE,
) -> User:
    uid = user_id or mk_user_id()
    return User(id=uid, tenant_id=DEFAULT_TEST_TENANT, status=status)


def _make_pending_user(user_id: UserId | None = None) -> User:
    uid = user_id or mk_user_id()
    return User(id=uid, tenant_id=DEFAULT_TEST_TENANT, status=UserStatus.PENDING_DELETION)


class TestRequestAccountDeletionUseCase:
    """RequestAccountDeletionUseCase — soft-delete an account."""

    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_id.return_value = Ok(_make_user())
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def use_case(
        self,
        mock_user_repo: AsyncMock,
    ) -> RequestAccountDeletionUseCase:
        return RequestAccountDeletionUseCase(user_repo=mock_user_repo)

    async def test_marks_user_pending_deletion(
        self,
        use_case: RequestAccountDeletionUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        user_id = mk_user_id()
        result = await use_case(RequestAccountDeletionInput(user_id=user_id))

        assert result.is_ok()
        output = result.unwrap()
        assert "deletion" in output.message.lower()
        mock_user_repo.save.assert_awaited_once()

    async def test_already_pending_is_idempotent(
        self,
        use_case: RequestAccountDeletionUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_id.return_value = Ok(
            _make_pending_user(),
        )
        result = await use_case(RequestAccountDeletionInput(user_id=mk_user_id()))
        assert result.is_ok()

    async def test_banned_user_cannot_delete(
        self,
        use_case: RequestAccountDeletionUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_id.return_value = Ok(
            _make_user(status=UserStatus.BANNED),
        )
        result = await use_case(RequestAccountDeletionInput(user_id=mk_user_id()))
        assert result.is_err()
        assert result.error is AppError.FORBIDDEN

    async def test_user_not_found_returns_error(
        self,
        use_case: RequestAccountDeletionUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        result = await use_case(RequestAccountDeletionInput(user_id=mk_user_id()))
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND


class TestRestoreAccountUseCase:
    """RestoreAccountUseCase — restore from pending deletion."""

    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_id.return_value = Ok(_make_pending_user())
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def use_case(self, mock_user_repo: AsyncMock) -> RestoreAccountUseCase:
        return RestoreAccountUseCase(user_repo=mock_user_repo)

    async def test_restores_pending_deletion(
        self,
        use_case: RestoreAccountUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        result = await use_case(RestoreAccountInput(user_id=mk_user_id()))
        assert result.is_ok()
        output = result.unwrap()
        assert "restored" in output.message.lower()
        mock_user_repo.save.assert_awaited_once()

    async def test_active_user_cannot_be_restored(
        self,
        use_case: RestoreAccountUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_id.return_value = Ok(_make_user())
        result = await use_case(RestoreAccountInput(user_id=mk_user_id()))
        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_banned_user_cannot_be_restored(
        self,
        use_case: RestoreAccountUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_id.return_value = Ok(
            _make_user(status=UserStatus.BANNED),
        )
        result = await use_case(RestoreAccountInput(user_id=mk_user_id()))
        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT
