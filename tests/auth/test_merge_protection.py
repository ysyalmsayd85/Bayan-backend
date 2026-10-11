"""Tests for merge protection — identity conflict / duplicate safety.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.B
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.auth.confirm_telegram_link_use_case import (
    ConfirmTelegramLinkInput,
    ConfirmTelegramLinkUseCase,
)
from application.use_cases.auth.resolve_identity_use_case import (
    ResolveIdentityInput,
    ResolveIdentityUseCase,
)
from domain.entities.user_identity import UserIdentity
from shared.errors import AppError
from shared.ids import IdentityId, UserId, mk_user_id
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT


class TestMergeProtection:
    """Merge protection — system prevents account merging via identity conflicts.

    The auth system is designed to prevent accidental or malicious merging
    of accounts.  These tests verify that:
      - A Telegram ID already linked to user A cannot be linked to user B.
      - Resolving an identity twice for the same provider returns the
        same central UserId.
      - The system does NOT create duplicate identities for the same
        provider+identity pair.
    """

    @pytest.fixture
    def mock_identity_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_provider.return_value = Err(AppError.NOT_FOUND)
        repo.save.return_value = Ok(None)
        return repo

    def _existing_identity(
        self,
        user_id: UserId,
        provider_identity: str = "12345",
    ) -> UserIdentity:
        return UserIdentity(
            tenant_id=DEFAULT_TEST_TENANT,
            id=IdentityId("id-existing"),
            user_id=user_id,
            provider="telegram",
            provider_identity=provider_identity,
        )

    async def test_resolve_identity_is_idempotent(
        self,
        mock_identity_repo: AsyncMock,
    ) -> None:
        """Resolving the same provider twice returns the same UserId."""
        user_id = mk_user_id()
        mock_identity_repo.get_by_provider.return_value = Ok(
            self._existing_identity(user_id),
        )

        use_case = ResolveIdentityUseCase(
            user_repo=AsyncMock(),
            identity_repo=mock_identity_repo,
        )
        first = await use_case(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity="12345",
            )
        )
        second = await use_case(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity="12345",
            )
        )

        assert first.unwrap().user_id == user_id
        assert second.unwrap().user_id == user_id

    async def test_confirm_link_rejects_cross_user_merge(
        self,
        mock_identity_repo: AsyncMock,
    ) -> None:
        """Linking an already-linked Telegram ID to a different user fails."""
        user_a = UserId("U-user-a")
        user_b = UserId("U-user-b")

        mock_identity_repo.get_by_provider.return_value = Ok(
            self._existing_identity(user_a),
        )

        use_case = ConfirmTelegramLinkUseCase(
            token_store=AsyncMock(),
            identity_repo=mock_identity_repo,
        )
        mock_token_store = AsyncMock()
        mock_token_store.get.return_value = f'{{"user_id": "{user_b}"}}'
        use_case._token_store = mock_token_store

        result = await use_case(
            ConfirmTelegramLinkInput(
                token="some-token",
                telegram_id=12345,
            )
        )
        assert result.is_err()
        assert result.error is AppError.IDENTITY_CONFLICT

    async def test_no_duplicate_identities_created(
        self,
        mock_identity_repo: AsyncMock,
    ) -> None:
        """Verify that save is not called when identity already exists."""
        user_id = mk_user_id()
        mock_identity_repo.get_by_provider.return_value = Ok(
            self._existing_identity(user_id),
        )

        use_case = ResolveIdentityUseCase(
            user_repo=AsyncMock(),
            identity_repo=mock_identity_repo,
        )
        await use_case(
            ResolveIdentityInput(
                provider="telegram",
                provider_identity="12345",
            )
        )

        mock_identity_repo.save.assert_not_called()
