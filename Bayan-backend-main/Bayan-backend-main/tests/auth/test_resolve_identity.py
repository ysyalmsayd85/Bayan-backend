"""Tests for ResolveIdentityUseCase — provider identity → central UserId.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.A
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.auth.resolve_identity_use_case import (
    ResolveIdentityInput,
    ResolveIdentityUseCase,
)
from domain.entities.user import User
from domain.entities.user_identity import UserIdentity
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import UserId, mk_identity_id
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT


class TestResolveIdentityUseCase:
    """ResolveIdentityUseCase — golden-rule enforcement at the auth boundary."""

    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def mock_identity_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_provider.return_value = Err(AppError.NOT_FOUND)
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def use_case(
        self,
        mock_user_repo: AsyncMock,
        mock_identity_repo: AsyncMock,
    ) -> ResolveIdentityUseCase:
        return ResolveIdentityUseCase(
            user_repo=mock_user_repo,
            identity_repo=mock_identity_repo,
        )

    async def test_existing_identity_returns_user_id(
        self,
        use_case: ResolveIdentityUseCase,
        mock_identity_repo: AsyncMock,
    ) -> None:
        existing_user_id = UserId("existing-1111")
        identity = UserIdentity(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_identity_id(),
            user_id=existing_user_id,
            provider="telegram",
            provider_identity="12345",
        )
        mock_identity_repo.get_by_provider.return_value = Ok(identity)

        result = await use_case(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity="12345",
            )
        )

        assert result.is_ok()
        output = result.unwrap()
        assert output.user_id == existing_user_id
        assert output.is_new_user is False

    async def test_new_identity_creates_account(
        self,
        use_case: ResolveIdentityUseCase,
        mock_user_repo: AsyncMock,
        mock_identity_repo: AsyncMock,
    ) -> None:
        result = await use_case(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity="99999",
                display_name="New User",
            )
        )

        assert result.is_ok()
        output = result.unwrap()
        assert output.is_new_user is True
        assert mock_user_repo.save.await_count == 1
        assert mock_identity_repo.save.await_count == 1

        saved_user: User = mock_user_repo.save.await_args[0][0]
        assert saved_user.display_name == "New User"
        assert saved_user.status is UserStatus.ACTIVE

    async def test_new_identity_with_google_provider(
        self,
        use_case: ResolveIdentityUseCase,
    ) -> None:
        result = await use_case(
            ResolveIdentityInput(
                provider="google",
                provider_identity="google-sub-abc-123",
                display_name="Google User",
            )
        )

        assert result.is_ok()
        output = result.unwrap()
        assert output.is_new_user is True

    async def test_identity_repo_unavailable(
        self,
        use_case: ResolveIdentityUseCase,
        mock_identity_repo: AsyncMock,
    ) -> None:
        mock_identity_repo.get_by_provider.return_value = Err(AppError.UNAVAILABLE)

        result = await use_case(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity="12345",
            )
        )

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_empty_display_name_uses_default(
        self,
        use_case: ResolveIdentityUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        await use_case(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity="11111",
                display_name="",
            )
        )

        saved_user: User = mock_user_repo.save.await_args[0][0]
        assert saved_user.display_name == ""
