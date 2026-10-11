"""Tests for small modules at 0 % coverage: BillingSettings, SystemStatsDTO re‑export,
TenantTier / TenantStatus enums."""

from __future__ import annotations

from enum import StrEnum

import pytest
from pydantic_settings import BaseSettings

from application.admin.get_system_stats_use_case import SystemStatsDTO as OriginalSystemStatsDTO
from application.dto.system_stats_dto import SystemStatsDTO
from config.billing_settings import BillingSettings
from domain.value_objects.tenant_tier import TenantStatus, TenantTier

# ═══════════════════════════════════════════════════════════════════════
# config/billing_settings.py — BillingSettings
# ═══════════════════════════════════════════════════════════════════════


class TestBillingSettings:
    """BillingSettings pydantic‑settings model."""

    def test_default_mock_disabled(self) -> None:
        settings = BillingSettings()
        assert settings.mock_billing_enabled is False

    def test_env_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BILLING_MOCK_BILLING_ENABLED", "false")
        settings = BillingSettings()
        assert settings.mock_billing_enabled is False

    def test_is_base_settings_instance(self) -> None:
        assert isinstance(BillingSettings(), BaseSettings)


# ═══════════════════════════════════════════════════════════════════════
# application/dto/system_stats_dto.py — re‑export
# ═══════════════════════════════════════════════════════════════════════


class TestSystemStatsDTOReexport:
    """SystemStatsDTO re‑exported via application.dto.system_stats_dto."""

    def test_can_import(self) -> None:
        from application.dto.system_stats_dto import SystemStatsDTO as S

        assert S is not None

    def test_same_class_as_original(self) -> None:
        assert SystemStatsDTO is OriginalSystemStatsDTO


# ═══════════════════════════════════════════════════════════════════════
# domain/value_objects/tenant_tier.py — TenantTier & TenantStatus
# ═══════════════════════════════════════════════════════════════════════


class TestTenantTier:
    """TenantTier StrEnum."""

    def test_is_strenum(self) -> None:
        assert issubclass(TenantTier, StrEnum)

    def test_all_members_present(self) -> None:
        assert set(TenantTier) == {TenantTier.FREE, TenantTier.BASIC, TenantTier.PRO, TenantTier.ENTERPRISE}

    def test_values(self) -> None:
        assert TenantTier.FREE.value == "FREE"
        assert TenantTier.BASIC.value == "BASIC"
        assert TenantTier.PRO.value == "PRO"
        assert TenantTier.ENTERPRISE.value == "ENTERPRISE"

    def test_string_comparable(self) -> None:
        assert TenantTier.FREE == "FREE"
        assert TenantTier.ENTERPRISE == "ENTERPRISE"

    def test_max_books(self) -> None:
        assert TenantTier.FREE.max_books == 100
        assert TenantTier.BASIC.max_books == 1000
        assert TenantTier.PRO.max_books == 10_000
        assert TenantTier.ENTERPRISE.max_books == 999_999

    def test_max_users(self) -> None:
        assert TenantTier.FREE.max_users == 1
        assert TenantTier.BASIC.max_users == 5
        assert TenantTier.PRO.max_users == 25
        assert TenantTier.ENTERPRISE.max_users == 999

    def test_api_rate_per_minute(self) -> None:
        assert TenantTier.FREE.api_rate_per_minute == 30
        assert TenantTier.BASIC.api_rate_per_minute == 100
        assert TenantTier.PRO.api_rate_per_minute == 500
        assert TenantTier.ENTERPRISE.api_rate_per_minute == 5_000

    def test_harvester_priority(self) -> None:
        assert TenantTier.FREE.harvester_priority == 0
        assert TenantTier.BASIC.harvester_priority == 1
        assert TenantTier.PRO.harvester_priority == 2
        assert TenantTier.ENTERPRISE.harvester_priority == 3


class TestTenantStatus:
    """TenantStatus StrEnum."""

    def test_is_strenum(self) -> None:
        assert issubclass(TenantStatus, StrEnum)

    def test_all_members_present(self) -> None:
        assert set(TenantStatus) == {TenantStatus.ACTIVE, TenantStatus.SUSPENDED, TenantStatus.TRIAL_EXPIRED}

    def test_values(self) -> None:
        assert TenantStatus.ACTIVE.value == "ACTIVE"
        assert TenantStatus.SUSPENDED.value == "SUSPENDED"
        assert TenantStatus.TRIAL_EXPIRED.value == "TRIAL_EXPIRED"

    def test_string_comparable(self) -> None:
        assert TenantStatus.ACTIVE == "ACTIVE"
        assert TenantStatus.TRIAL_EXPIRED == "TRIAL_EXPIRED"
