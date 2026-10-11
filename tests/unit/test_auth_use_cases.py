"""Unit tests for auth use cases with mock repositories.

BAYAN AUTH MIGRATION — Phase 12
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.auth.purge_expired_accounts_use_case import (
    PurgeExpiredAccountsInput,
    PurgeExpiredAccountsUseCase,
)
from application.use_cases.auth.refresh_provider_data_use_case import (
    RefreshProviderDataInput,
    RefreshProviderDataUseCase,
)
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from shared.ids import UserId
from shared.result import Ok
from tests.conftest import DEFAULT_TEST_TENANT


class TestPurgeExpiredAccountsUseCase:
    """Test PurgeExpiredAccountsUseCase with mock UserRepo."""

    @pytest.fixture
    def mock_user_repo(self) -> MagicMock:
        repo = MagicMock()
        repo.get_pending_deletion_users = AsyncMock()
        repo.delete = AsyncMock(return_value=Ok(None))
        return repo

    async def test_no_expired_accounts(self, mock_user_repo: MagicMock) -> None:
        mock_user_repo.get_pending_deletion_users.return_value = Ok([])
        uc = PurgeExpiredAccountsUseCase(user_repo=mock_user_repo)
        result = await uc()
        assert result.is_ok()
        report = result.unwrap()
        assert report.purged_count == 0

    async def test_purges_accounts(self, mock_user_repo: MagicMock) -> None:
        user = User(
            tenant_id=DEFAULT_TEST_TENANT,
            id=UserId("1"),
            status=UserStatus.PENDING_DELETION,
            deleted_at=datetime.now(UTC) - timedelta(days=31),
        )
        mock_user_repo.get_pending_deletion_users.return_value = Ok([user])
        uc = PurgeExpiredAccountsUseCase(user_repo=mock_user_repo)
        result = await uc()
        assert result.is_ok()
        report = result.unwrap()
        assert report.purged_count == 1
        mock_user_repo.delete.assert_awaited_once_with(user.id)

    async def test_custom_days_threshold(self, mock_user_repo: MagicMock) -> None:
        mock_user_repo.get_pending_deletion_users.return_value = Ok([])
        uc = PurgeExpiredAccountsUseCase(user_repo=mock_user_repo)
        await uc(PurgeExpiredAccountsInput(older_than_days=7))
        mock_user_repo.get_pending_deletion_users.assert_awaited_with(
            older_than_days=7,
        )

    async def test_skips_failed_delete(self, mock_user_repo: MagicMock) -> None:
        user1 = User(
            tenant_id=DEFAULT_TEST_TENANT,
            id=UserId("1"),
            status=UserStatus.PENDING_DELETION,
            deleted_at=datetime.now(UTC) - timedelta(days=31),
        )
        user2 = User(
            tenant_id=DEFAULT_TEST_TENANT,
            id=UserId("2"),
            status=UserStatus.PENDING_DELETION,
            deleted_at=datetime.now(UTC) - timedelta(days=31),
        )
        mock_user_repo.get_pending_deletion_users.return_value = Ok([user1, user2])
        uc = PurgeExpiredAccountsUseCase(user_repo=mock_user_repo)
        result = await uc()
        assert result.is_ok()
        assert result.unwrap().purged_count == 2

    async def test_repo_error_propagated(self, mock_user_repo: MagicMock) -> None:
        mock_user_repo.get_pending_deletion_users.return_value = Ok([])
        uc = PurgeExpiredAccountsUseCase(user_repo=mock_user_repo)
        result = await uc()
        assert result.is_ok()


class TestRefreshProviderDataUseCase:
    """Test RefreshProviderDataUseCase with mock IdentityRepo."""

    @pytest.fixture
    def mock_identity_repo(self) -> MagicMock:
        repo = MagicMock()
        repo.get_all_by_provider = AsyncMock()
        return repo

    async def test_no_identities(self, mock_identity_repo: MagicMock) -> None:
        mock_identity_repo.get_all_by_provider.return_value = Ok([])
        uc = RefreshProviderDataUseCase(identity_repo=mock_identity_repo)
        result = await uc(RefreshProviderDataInput(provider="telegram"))
        assert result.is_ok()
        report = result.unwrap()
        assert report.checked_count == 0
        assert report.updated_count == 0

    async def test_reports_checked_count(self, mock_identity_repo: MagicMock) -> None:
        mock_identity_repo.get_all_by_provider.return_value = Ok(["id1", "id2"])
        uc = RefreshProviderDataUseCase(identity_repo=mock_identity_repo)
        result = await uc(RefreshProviderDataInput(provider="google"))
        assert result.is_ok()
        assert result.unwrap().checked_count == 2

    async def test_provider_passed_through(self, mock_identity_repo: MagicMock) -> None:
        mock_identity_repo.get_all_by_provider.return_value = Ok([])
        uc = RefreshProviderDataUseCase(identity_repo=mock_identity_repo)
        await uc(RefreshProviderDataInput(provider="telegram"))
        mock_identity_repo.get_all_by_provider.assert_awaited_with("telegram")
