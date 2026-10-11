"""Comprehensive unit tests for billing and auth use cases.

Covers:
  - ListAvailableTiersUseCase
  - GetCurrentPlanUseCase
  - SelectTierUseCase
  - PurgeExpiredAccountsUseCase
  - RefreshProviderDataUseCase
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from application.ports.external.billing_port import BillingPort, TierInfo
from application.use_cases.auth.purge_expired_accounts_use_case import (
    PurgeExpiredAccountsInput,
    PurgeExpiredAccountsOutput,
    PurgeExpiredAccountsUseCase,
)
from application.use_cases.auth.refresh_provider_data_use_case import (
    RefreshProviderDataInput,
    RefreshProviderDataOutput,
    RefreshProviderDataUseCase,
)
from application.use_cases.billing.get_current_plan_uc import (
    CurrentPlanOutput,
    GetCurrentPlanUseCase,
)
from application.use_cases.billing.list_available_tiers_uc import (
    ListAvailableTiersUseCase,
)
from application.use_cases.billing.select_tier_uc import (
    SelectTierInput,
    SelectTierUseCase,
)
from domain.entities.user import User
from domain.value_objects.tenant_tier import TenantTier
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import TenantId, UserId
from shared.result import Err, Ok
from shared.time_utils import utc_now

# ═══════════════════════════════════════════════════════════════════
# Shared fixtures
# ═══════════════════════════════════════════════════════════════════


@pytest.fixture
def billing_port() -> AsyncMock:
    return AsyncMock(spec=BillingPort)


@pytest.fixture
def user_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def identity_repo() -> AsyncMock:
    return AsyncMock()


TIER_FREE = TierInfo(
    tier=TenantTier.FREE,
    max_books=100,
    max_users=1,
    api_rate_per_minute=30,
    harvester_priority=0,
)
TIER_BASIC = TierInfo(
    tier=TenantTier.BASIC,
    max_books=1000,
    max_users=5,
    api_rate_per_minute=100,
    harvester_priority=1,
)
TIER_PRO = TierInfo(
    tier=TenantTier.PRO,
    max_books=10000,
    max_users=25,
    api_rate_per_minute=500,
    harvester_priority=2,
)


# ═══════════════════════════════════════════════════════════════════
# Helper
# ═══════════════════════════════════════════════════════════════════


def _make_pending_deletion_user(uid: str, tenant_id: str = "t1") -> User:
    return User(
        tenant_id=TenantId(tenant_id),
        id=UserId(uid),
        display_name=f"user_{uid}",
        status=UserStatus.PENDING_DELETION,
        created_at=utc_now(),
        updated_at=utc_now(),
        deleted_at=utc_now() - timedelta(days=31),
    )


# ═══════════════════════════════════════════════════════════════════
# A. Billing use cases
# ═══════════════════════════════════════════════════════════════════


class TestListAvailableTiersUseCase:
    """ListAvailableTiersUseCase — billing_port.list_available_tiers()."""

    async def test_returns_tiers(self, billing_port: AsyncMock) -> None:
        billing_port.list_available_tiers.return_value = Ok(
            [TIER_FREE, TIER_BASIC, TIER_PRO],
        )
        uc = ListAvailableTiersUseCase(billing_port=billing_port)
        result = await uc()

        assert result.is_ok()
        assert result.unwrap() == [TIER_FREE, TIER_BASIC, TIER_PRO]

    async def test_repo_error(self, billing_port: AsyncMock) -> None:
        billing_port.list_available_tiers.return_value = Err(AppError.UNAVAILABLE)
        uc = ListAvailableTiersUseCase(billing_port=billing_port)
        result = await uc()

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


class TestGetCurrentPlanUseCase:
    """GetCurrentPlanUseCase — billing_port.get_current_tier() + list_available_tiers()."""

    async def test_success(self, billing_port: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        billing_port.get_current_tier.return_value = Ok(TenantTier.PRO)
        billing_port.list_available_tiers.return_value = Ok(
            [TIER_FREE, TIER_BASIC, TIER_PRO],
        )
        uc = GetCurrentPlanUseCase(billing_port=billing_port)
        result = await uc(tenant_id=tenant_id)

        assert result.is_ok()
        plan = result.unwrap()
        assert isinstance(plan, CurrentPlanOutput)
        assert plan.tenant_id == tenant_id
        assert plan.tier is TenantTier.PRO
        assert plan.limits == TIER_PRO

    async def test_tier_not_found_in_available_tiers(self, billing_port: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        billing_port.get_current_tier.return_value = Ok(TenantTier.PRO)
        billing_port.list_available_tiers.return_value = Ok([TIER_FREE, TIER_BASIC])
        uc = GetCurrentPlanUseCase(billing_port=billing_port)

        result = await uc(tenant_id=tenant_id)
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_get_current_tier_returns_err(self, billing_port: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        billing_port.get_current_tier.return_value = Err(AppError.NOT_FOUND)
        uc = GetCurrentPlanUseCase(billing_port=billing_port)
        result = await uc(tenant_id=tenant_id)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_list_available_tiers_returns_err(self, billing_port: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        billing_port.get_current_tier.return_value = Ok(TenantTier.FREE)
        billing_port.list_available_tiers.return_value = Err(AppError.UNAVAILABLE)
        uc = GetCurrentPlanUseCase(billing_port=billing_port)
        result = await uc(tenant_id=tenant_id)

        assert result.is_err()
        assert result.error is AppError.INTERNAL


class TestSelectTierUseCase:
    """SelectTierUseCase — billing_port.select_tier()."""

    async def test_success(self, billing_port: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        billing_port.select_tier.return_value = Ok(TenantTier.PRO)
        uc = SelectTierUseCase(billing_port=billing_port)
        input_dto = SelectTierInput(tenant_id=tenant_id, tier=TenantTier.PRO)
        result = await uc(input_dto=input_dto)

        assert result.is_ok()
        assert result.unwrap() is TenantTier.PRO
        billing_port.select_tier.assert_awaited_once_with(
            tenant_id=tenant_id,
            tier=TenantTier.PRO,
        )

    async def test_repo_error(self, billing_port: AsyncMock) -> None:
        tenant_id = TenantId("t1")
        billing_port.select_tier.return_value = Err(AppError.NOT_FOUND)
        uc = SelectTierUseCase(billing_port=billing_port)
        input_dto = SelectTierInput(tenant_id=tenant_id, tier=TenantTier.PRO)
        result = await uc(input_dto=input_dto)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND


# ═══════════════════════════════════════════════════════════════════
# B. Auth use cases
# ═══════════════════════════════════════════════════════════════════


class TestPurgeExpiredAccountsUseCase:
    """PurgeExpiredAccountsUseCase — user_repo.get_pending_deletion_users() + delete()."""

    async def test_purges_expired_users(self, user_repo: AsyncMock) -> None:
        users = [_make_pending_deletion_user("1"), _make_pending_deletion_user("2")]
        user_repo.get_pending_deletion_users.return_value = Ok(users)
        user_repo.delete.return_value = Ok(None)
        uc = PurgeExpiredAccountsUseCase(user_repo=user_repo)
        result = await uc()

        assert result.is_ok()
        assert result.unwrap().purged_count == 2
        assert user_repo.delete.await_count == 2

    async def test_no_expired_users(self, user_repo: AsyncMock) -> None:
        user_repo.get_pending_deletion_users.return_value = Ok([])
        uc = PurgeExpiredAccountsUseCase(user_repo=user_repo)
        result = await uc()

        assert result.is_ok()
        assert result.unwrap().purged_count == 0

    async def test_skip_failed_deletes(self, user_repo: AsyncMock) -> None:
        users = [_make_pending_deletion_user("1"), _make_pending_deletion_user("2"), _make_pending_deletion_user("3")]
        user_repo.get_pending_deletion_users.return_value = Ok(users)

        async def delete_side_effect(user_id: UserId) -> Err | Ok:
            if user_id == UserId("2"):
                return Err(AppError.UNAVAILABLE)
            return Ok(None)

        user_repo.delete.side_effect = delete_side_effect
        uc = PurgeExpiredAccountsUseCase(user_repo=user_repo)
        result = await uc()

        assert result.is_ok()
        assert result.unwrap().purged_count == 2

    async def test_default_input_dto(self, user_repo: AsyncMock) -> None:
        user_repo.get_pending_deletion_users.return_value = Ok([])
        uc = PurgeExpiredAccountsUseCase(user_repo=user_repo)
        await uc()

        user_repo.get_pending_deletion_users.assert_awaited_with(older_than_days=30)

    async def test_custom_older_than_days(self, user_repo: AsyncMock) -> None:
        user_repo.get_pending_deletion_users.return_value = Ok([])
        uc = PurgeExpiredAccountsUseCase(user_repo=user_repo)
        await uc(PurgeExpiredAccountsInput(older_than_days=7))

        user_repo.get_pending_deletion_users.assert_awaited_with(older_than_days=7)

    async def test_get_pending_deletion_users_returns_err(self, user_repo: AsyncMock) -> None:
        user_repo.get_pending_deletion_users.return_value = Err(AppError.UNAVAILABLE)
        uc = PurgeExpiredAccountsUseCase(user_repo=user_repo)
        result = await uc()

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_error_propagation(self, user_repo: AsyncMock) -> None:
        user_repo.get_pending_deletion_users.return_value = Err(AppError.INTERNAL)
        uc = PurgeExpiredAccountsUseCase(user_repo=user_repo)
        result = await uc()

        assert result.is_err()
        assert result.error is AppError.INTERNAL


class TestRefreshProviderDataUseCase:
    """RefreshProviderDataUseCase — identity_repo.get_all_by_provider()."""

    async def test_returns_checked_count(self, identity_repo: AsyncMock) -> None:
        identity_repo.get_all_by_provider.return_value = Ok(["id1", "id2", "id3"])
        uc = RefreshProviderDataUseCase(identity_repo=identity_repo)
        input_dto = RefreshProviderDataInput(provider="telegram")
        result = await uc(input_dto=input_dto)

        assert result.is_ok()
        output = result.unwrap()
        assert output.checked_count == 3
        assert output.updated_count == 0

    async def test_zero_checked_on_error(self, identity_repo: AsyncMock) -> None:
        identity_repo.get_all_by_provider.return_value = Ok([])
        uc = RefreshProviderDataUseCase(identity_repo=identity_repo)
        result = await uc(RefreshProviderDataInput(provider="google"))

        assert result.is_ok()
        assert result.unwrap().checked_count == 0

    async def test_error_propagation(self, identity_repo: AsyncMock) -> None:
        identity_repo.get_all_by_provider.return_value = Err(AppError.UNAVAILABLE)
        uc = RefreshProviderDataUseCase(identity_repo=identity_repo)
        result = await uc(RefreshProviderDataInput(provider="telegram"))

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_empty_identities(self, identity_repo: AsyncMock) -> None:
        identity_repo.get_all_by_provider.return_value = Ok([])
        uc = RefreshProviderDataUseCase(identity_repo=identity_repo)
        result = await uc(RefreshProviderDataInput(provider="telegram"))

        assert result.is_ok()
        assert result.unwrap() == RefreshProviderDataOutput(checked_count=0, updated_count=0)

    async def test_provider_passed_through(self, identity_repo: AsyncMock) -> None:
        identity_repo.get_all_by_provider.return_value = Ok([])
        uc = RefreshProviderDataUseCase(identity_repo=identity_repo)
        await uc(RefreshProviderDataInput(provider="telegram"))

        identity_repo.get_all_by_provider.assert_awaited_once_with("telegram")
