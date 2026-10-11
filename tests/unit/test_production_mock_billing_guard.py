"""Tests for B2: production mock-billing boot guard.

Verifies that mock billing is never silently used in a production
environment — boot must fail with a clear, actionable error.
"""

from __future__ import annotations

import pytest

from infrastructure.bootstrap_features import _enforce_production_mock_billing_guard


class TestProductionMockBillingGuard:
    """Unit tests for the production mock-billing boot guard."""

    def test_production_with_mock_raises(self) -> None:
        with pytest.raises(RuntimeError, match="Mock billing is enabled"):
            _enforce_production_mock_billing_guard(
                environment="production",
                mock_billing_enabled=True,
            )

    def test_production_uppercase_environment_raises(self) -> None:
        with pytest.raises(RuntimeError, match="Mock billing is enabled"):
            _enforce_production_mock_billing_guard(
                environment="PRODUCTION",
                mock_billing_enabled=True,
            )

    def test_production_with_mock_disabled_ok(self) -> None:
        _enforce_production_mock_billing_guard(
            environment="production",
            mock_billing_enabled=False,
        )

    def test_development_with_mock_ok(self) -> None:
        _enforce_production_mock_billing_guard(
            environment="development",
            mock_billing_enabled=True,
        )

    def test_development_with_mock_disabled_ok(self) -> None:
        _enforce_production_mock_billing_guard(
            environment="development",
            mock_billing_enabled=False,
        )
