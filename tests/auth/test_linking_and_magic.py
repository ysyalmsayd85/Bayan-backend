"""Tests for Telegram deep-link linking — request and confirm flow.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.B
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.auth.confirm_telegram_link_use_case import (
    ConfirmTelegramLinkInput,
    ConfirmTelegramLinkUseCase,
)
from application.use_cases.auth.request_telegram_link_use_case import (
    RequestTelegramLinkInput,
    RequestTelegramLinkUseCase,
)
from domain.entities.user_identity import UserIdentity
from shared.errors import AppError
from shared.ids import IdentityId, UserId, mk_user_id
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT


class TestRequestTelegramLinkUseCase:
    """RequestTelegramLinkUseCase — generates deep-link tokens."""

    @pytest.fixture
    def mock_token_store(self) -> AsyncMock:
        store = AsyncMock()
        store.setex.return_value = None
        return store

    @pytest.fixture
    def mock_hasher(self) -> MagicMock:
        hasher = MagicMock()
        hasher.generate_token.return_value = "mock-token-123"
        return hasher

    @pytest.fixture
    def use_case(
        self,
        mock_token_store: AsyncMock,
        mock_hasher: AsyncMock,
    ) -> RequestTelegramLinkUseCase:
        return RequestTelegramLinkUseCase(
            token_store=mock_token_store,
            hasher=mock_hasher,
        )

    async def test_returns_deep_link_with_token(
        self,
        use_case: RequestTelegramLinkUseCase,
        mock_token_store: AsyncMock,
        mock_hasher: AsyncMock,
    ) -> None:
        user_id = mk_user_id()
        result = await use_case(RequestTelegramLinkInput(user_id=user_id))

        assert result.is_ok()
        output = result.unwrap()
        assert output.token == "mock-token-123"
        assert "t.me/ZamzamBot?start=mock-token-123" in output.deep_link
        mock_hasher.generate_token.assert_called_once_with(length=32)
        mock_token_store.setex.assert_awaited_once()

    async def test_store_unavailable_returns_error(
        self,
        use_case: RequestTelegramLinkUseCase,
        mock_token_store: AsyncMock,
    ) -> None:
        mock_token_store.setex.side_effect = RuntimeError("Redis down")
        result = await use_case(RequestTelegramLinkInput(user_id=mk_user_id()))
        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_stores_json_with_user_id(
        self,
        use_case: RequestTelegramLinkUseCase,
        mock_token_store: AsyncMock,
    ) -> None:
        user_id = mk_user_id()
        await use_case(RequestTelegramLinkInput(user_id=user_id))

        args = mock_token_store.setex.await_args
        assert args is not None
        key, payload, ttl = args[0]
        assert key.startswith("link:")
        assert str(user_id) in payload
        assert ttl == 300


class TestConfirmTelegramLinkUseCase:
    """ConfirmTelegramLinkUseCase — validates token and links identity."""

    @pytest.fixture
    def mock_token_store(self) -> AsyncMock:
        store = AsyncMock()
        store.get.return_value = '{"user_id": "U-abc123"}'
        store.delete.return_value = None
        return store

    @pytest.fixture
    def mock_identity_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_provider.return_value = Err(AppError.NOT_FOUND)
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def use_case(
        self,
        mock_token_store: AsyncMock,
        mock_identity_repo: AsyncMock,
    ) -> ConfirmTelegramLinkUseCase:
        return ConfirmTelegramLinkUseCase(
            token_store=mock_token_store,
            identity_repo=mock_identity_repo,
        )

    async def test_links_identity(
        self,
        use_case: ConfirmTelegramLinkUseCase,
        mock_identity_repo: AsyncMock,
    ) -> None:
        result = await use_case(
            ConfirmTelegramLinkInput(
                token="valid-token",
                telegram_id=123456,
            )
        )

        assert result.is_ok()
        output = result.unwrap()
        assert str(output.user_id) == "U-abc123"
        assert output.identity.provider == "telegram"
        assert output.identity.provider_identity == "123456"

    async def test_invalid_token_returns_error(
        self,
        use_case: ConfirmTelegramLinkUseCase,
        mock_token_store: AsyncMock,
    ) -> None:
        mock_token_store.get.return_value = None
        result = await use_case(
            ConfirmTelegramLinkInput(
                token="expired-token",
                telegram_id=123456,
            )
        )
        assert result.is_err()
        assert result.error is AppError.TOKEN_INVALID

    async def test_corrupted_payload_returns_error(
        self,
        use_case: ConfirmTelegramLinkUseCase,
        mock_token_store: AsyncMock,
    ) -> None:
        mock_token_store.get.return_value = "not-json"
        result = await use_case(
            ConfirmTelegramLinkInput(
                token="bad-token",
                telegram_id=123456,
            )
        )
        assert result.is_err()
        assert result.error is AppError.TOKEN_INVALID

    async def test_already_linked_same_user_idempotent(
        self,
        use_case: ConfirmTelegramLinkUseCase,
        mock_identity_repo: AsyncMock,
    ) -> None:
        identity = UserIdentity(
            tenant_id=DEFAULT_TEST_TENANT,
            id=IdentityId("id-1111"),
            user_id=UserId("U-abc123"),
            provider="telegram",
            provider_identity="123456",
        )
        mock_identity_repo.get_by_provider.return_value = Ok(identity)

        result = await use_case(
            ConfirmTelegramLinkInput(
                token="valid-token",
                telegram_id=123456,
            )
        )
        assert result.is_ok()

    async def test_already_linked_different_user_returns_conflict(
        self,
        use_case: ConfirmTelegramLinkUseCase,
        mock_identity_repo: AsyncMock,
    ) -> None:
        identity = UserIdentity(
            tenant_id=DEFAULT_TEST_TENANT,
            id=IdentityId("id-2222"),
            user_id=UserId("U-other-user"),
            provider="telegram",
            provider_identity="123456",
        )
        mock_identity_repo.get_by_provider.return_value = Ok(identity)

        result = await use_case(
            ConfirmTelegramLinkInput(
                token="valid-token",
                telegram_id=123456,
            )
        )
        assert result.is_err()
        assert result.error is AppError.IDENTITY_CONFLICT

    async def test_deletes_token_after_success(
        self,
        use_case: ConfirmTelegramLinkUseCase,
        mock_token_store: AsyncMock,
    ) -> None:
        await use_case(
            ConfirmTelegramLinkInput(
                token="valid-token",
                telegram_id=123456,
            )
        )
        mock_token_store.delete.assert_awaited_with("link:valid-token")
