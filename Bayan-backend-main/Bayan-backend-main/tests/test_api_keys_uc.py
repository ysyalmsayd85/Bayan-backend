from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from application.use_cases.api_keys.authenticate_api_key_uc import (
    AuthenticateApiKeyOutput,
    AuthenticateApiKeyUseCase,
)
from application.use_cases.api_keys.create_api_key_uc import (
    CreateApiKeyInput,
    CreateApiKeyOutput,
    CreateApiKeyUseCase,
)
from application.use_cases.api_keys.list_api_keys_uc import (
    ListApiKeysOutput,
    ListApiKeysUseCase,
)
from application.use_cases.api_keys.revoke_api_key_uc import (
    RevokeApiKeyInput,
    RevokeApiKeyOutput,
    RevokeApiKeyUseCase,
)
from domain.entities.api_key import ApiKey
from domain.value_objects.api_key_scope import ApiKeyScope
from shared.errors import AppError
from shared.ids import TenantId, UserId
from shared.result import Err, Ok
from shared.tenant_context import TenantContext


@pytest.fixture(autouse=True)
def _reset_tenant_context() -> None:
    TenantContext.reset()


@pytest.fixture
def api_key_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def tenant_repo() -> AsyncMock:
    return AsyncMock()


def _make_key(tenant_id: TenantId, is_active: bool = True, expires_at: datetime | None = None) -> ApiKey:
    return ApiKey(
        id="key1",
        tenant_id=tenant_id,
        created_by=UserId("usr1"),
        name="Test Key",
        key_hash="abc123",
        key_prefix="bayan_sk_...",
        scopes=frozenset({ApiKeyScope.BOOKS_READ}),
        is_active=is_active,
        created_at=datetime.now(UTC),
        last_used_at=None,
        expires_at=expires_at,
    )


class TestAuthenticateApiKey:
    @pytest.fixture
    def auth_uc(self, api_key_repo: AsyncMock) -> AuthenticateApiKeyUseCase:
        return AuthenticateApiKeyUseCase(api_key_repo)

    async def test_success(self, auth_uc: AuthenticateApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        key = _make_key(tenant_id)
        api_key_repo.get_by_hash.return_value = Ok(key)
        api_key_repo.save.return_value = Ok(None)

        result = await auth_uc("bayan_sk_test123")
        assert result.is_ok()
        output = result.unwrap()
        assert output.key.id == "key1"
        api_key_repo.save.assert_awaited_once()

    async def test_invalid_prefix(self, auth_uc: AuthenticateApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        result = await auth_uc("invalid_key")
        assert result.is_err()
        assert result.unwrap_err().name == "INVALID_INPUT"
        api_key_repo.get_by_hash.assert_not_awaited()

    async def test_key_not_found(self, auth_uc: AuthenticateApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        api_key_repo.get_by_hash.return_value = Err(AppError.NOT_FOUND)
        result = await auth_uc("bayan_sk_test123")
        assert result.is_err()
        assert result.unwrap_err().name == "UNAUTHENTICATED"

    async def test_inactive_key(self, auth_uc: AuthenticateApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        key = _make_key(tenant_id, is_active=False)
        api_key_repo.get_by_hash.return_value = Ok(key)
        result = await auth_uc("bayan_sk_test123")
        assert result.is_err()
        assert result.unwrap_err().name == "UNAUTHENTICATED"

    async def test_expired_key(self, auth_uc: AuthenticateApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        past = datetime.now(UTC) - timedelta(days=1)
        key = _make_key(tenant_id, expires_at=past)
        api_key_repo.get_by_hash.return_value = Ok(key)
        result = await auth_uc("bayan_sk_test123")
        assert result.is_err()
        assert result.unwrap_err().name == "UNAUTHENTICATED"


class TestCreateApiKey:
    @pytest.fixture
    def create_uc(self, api_key_repo: AsyncMock, tenant_repo: AsyncMock) -> CreateApiKeyUseCase:
        return CreateApiKeyUseCase(api_key_repo, tenant_repo)

    async def test_success(
        self, create_uc: CreateApiKeyUseCase, api_key_repo: AsyncMock, tenant_repo: AsyncMock
    ) -> None:
        tenant_id = TenantId("t1")
        TenantContext.set(tenant_id)
        tenant_repo.get_by_id.return_value = Ok("found")
        api_key_repo.save.return_value = Ok(None)

        result = await create_uc(
            CreateApiKeyInput(
                name="My Key",
                scopes=[ApiKeyScope.BOOKS_READ],
                user_id=UserId("usr1"),
            )
        )
        assert result.is_ok()
        output = result.unwrap()
        assert output.name == "My Key"
        assert ApiKeyScope.BOOKS_READ in output.scopes
        assert output.plaintext_key.startswith("bayan_sk_")

    async def test_no_tenant_context(
        self, create_uc: CreateApiKeyUseCase, api_key_repo: AsyncMock, tenant_repo: AsyncMock
    ) -> None:
        TenantContext.reset()
        result = await create_uc(
            CreateApiKeyInput(
                name="My Key",
                scopes=[ApiKeyScope.BOOKS_READ],
                user_id=UserId("usr1"),
            )
        )
        assert result.is_err()
        assert result.unwrap_err().name == "INVALID_INPUT"

    async def test_tenant_not_found(
        self, create_uc: CreateApiKeyUseCase, api_key_repo: AsyncMock, tenant_repo: AsyncMock
    ) -> None:
        TenantContext.set(TenantId("t1"))
        tenant_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        result = await create_uc(
            CreateApiKeyInput(
                name="My Key",
                scopes=[ApiKeyScope.BOOKS_READ],
                user_id=UserId("usr1"),
            )
        )
        assert result.is_err()

    async def test_save_error(
        self, create_uc: CreateApiKeyUseCase, api_key_repo: AsyncMock, tenant_repo: AsyncMock
    ) -> None:
        TenantContext.set(TenantId("t1"))
        tenant_repo.get_by_id.return_value = Ok("found")
        api_key_repo.save.return_value = Err(AppError.INTERNAL)
        result = await create_uc(
            CreateApiKeyInput(
                name="My Key",
                scopes=[ApiKeyScope.BOOKS_READ],
                user_id=UserId("usr1"),
            )
        )
        assert result.is_err()


class TestListApiKeys:
    @pytest.fixture
    def list_uc(self, api_key_repo: AsyncMock) -> ListApiKeysUseCase:
        return ListApiKeysUseCase(api_key_repo)

    async def test_success(self, list_uc: ListApiKeysUseCase, api_key_repo: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        TenantContext.set(tenant_id)
        key = _make_key(tenant_id)
        api_key_repo.list_by_tenant.return_value = Ok([key])

        result = await list_uc()
        assert result.is_ok()
        assert len(result.unwrap().keys) == 1

    async def test_no_tenant_context(self, list_uc: ListApiKeysUseCase, api_key_repo: AsyncMock) -> None:
        TenantContext.reset()
        result = await list_uc()
        assert result.is_err()
        assert result.unwrap_err().name == "INVALID_INPUT"

    async def test_repo_error(self, list_uc: ListApiKeysUseCase, api_key_repo: AsyncMock) -> None:
        TenantContext.set(TenantId("t1"))
        api_key_repo.list_by_tenant.return_value = Err(AppError.INTERNAL)
        result = await list_uc()
        assert result.is_err()


class TestRevokeApiKey:
    @pytest.fixture
    def revoke_uc(self, api_key_repo: AsyncMock) -> RevokeApiKeyUseCase:
        return RevokeApiKeyUseCase(api_key_repo)

    async def test_success(self, revoke_uc: RevokeApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        TenantContext.set(tenant_id)
        key = _make_key(tenant_id)
        api_key_repo.get_by_id.return_value = Ok(key)
        api_key_repo.save.return_value = Ok(None)

        result = await revoke_uc(RevokeApiKeyInput(key_id="key1"))
        assert result.is_ok()
        output = result.unwrap()
        assert output.was_revoked is True

    async def test_no_tenant_context(self, revoke_uc: RevokeApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        TenantContext.reset()
        result = await revoke_uc(RevokeApiKeyInput(key_id="key1"))
        assert result.is_err()
        assert result.unwrap_err().name == "INVALID_INPUT"

    async def test_key_not_found(self, revoke_uc: RevokeApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        TenantContext.set(TenantId("t1"))
        api_key_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        result = await revoke_uc(RevokeApiKeyInput(key_id="key1"))
        assert result.is_err()

    async def test_wrong_tenant(self, revoke_uc: RevokeApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        key = _make_key(TenantId("other_tenant"))
        TenantContext.set(TenantId("t1"))
        api_key_repo.get_by_id.return_value = Ok(key)
        result = await revoke_uc(RevokeApiKeyInput(key_id="key1"))
        assert result.is_err()
        assert result.unwrap_err().name == "FORBIDDEN"

    async def test_already_inactive(self, revoke_uc: RevokeApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        TenantContext.set(tenant_id)
        key = _make_key(tenant_id, is_active=False)
        api_key_repo.get_by_id.return_value = Ok(key)
        result = await revoke_uc(RevokeApiKeyInput(key_id="key1"))
        assert result.is_ok()
        assert result.unwrap().was_revoked is False
        api_key_repo.save.assert_not_awaited()

    async def test_save_error(self, revoke_uc: RevokeApiKeyUseCase, api_key_repo: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        TenantContext.set(tenant_id)
        key = _make_key(tenant_id)
        api_key_repo.get_by_id.return_value = Ok(key)
        api_key_repo.save.return_value = Err(AppError.INTERNAL)
        result = await revoke_uc(RevokeApiKeyInput(key_id="key1"))
        assert result.is_err()


class TestApiKeyEntity:
    def test_revoke_sets_inactive(self) -> None:
        key = _make_key(TenantId("t1"))
        revoked = key.revoke()
        assert revoked.is_active is False

    def test_mark_used_updates_last_used(self) -> None:
        key = _make_key(TenantId("t1"))
        assert key.last_used_at is None
        marked = key.mark_used()
        assert marked.last_used_at is not None

    def test_generate_key_prefix(self) -> None:
        result = ApiKey.generate_key_prefix("bayan_sk_abcdefghijklmnopqrstuvwxyz")
        assert result == "bayan_sk_abcdefg..."
