"""Unit tests for the Stripe billing settings (F1 — live PSP configuration).

Guards the contract that ``bootstrap_features`` relies on to switch between
the mock and real adapters:

- ``BILLING_STRIPE_*`` env vars map onto ``StripeBillingSettings`` fields.
- ``BILLING_STRIPE_PRICE_IDS`` parses as a JSON ``dict[str, str]`` (tier →
  Stripe Price id).
- ``BillingSettings.mock_billing_enabled`` defaults to ``False`` so a
  production deployment that only sets ``ENVIRONMENT=production`` (and omits
  ``BILLING_MOCK_BILLING_ENABLED``) wires the real PSP adapter — the purpose
  of F1.  The B2 guard then rejects any environment that *explicitly* turns
  the mock back on in production.
"""

from __future__ import annotations

import pytest

from config.billing_settings import BillingSettings, StripeBillingSettings

_STRIPE_ENV_VARS = (
    "BILLING_STRIPE_SECRET_KEY",
    "BILLING_STRIPE_WEBHOOK_SECRET",
    "BILLING_STRIPE_SUCCESS_URL",
    "BILLING_STRIPE_CANCEL_URL",
    "BILLING_STRIPE_PRICE_IDS",
    "BILLING_STRIPE_WEBHOOK_TOLERANCE_SECONDS",
)


@pytest.fixture(autouse=True)
def _clean_stripe_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate settings from any ambient BILLING_* variables."""
    for var in (*_STRIPE_ENV_VARS, "BILLING_MOCK_BILLING_ENABLED"):
        monkeypatch.delenv(var, raising=False)


class TestStripeBillingSettingsEnvMapping:
    def test_fields_populated_from_billing_stripe_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BILLING_STRIPE_SECRET_KEY", "sk_test_xquiz")
        monkeypatch.setenv("BILLING_STRIPE_WEBHOOK_SECRET", "whsec_abc123")
        monkeypatch.setenv("BILLING_STRIPE_SUCCESS_URL", "https://app.example/success")
        monkeypatch.setenv("BILLING_STRIPE_CANCEL_URL", "https://app.example/cancel")
        monkeypatch.setenv("BILLING_STRIPE_WEBHOOK_TOLERANCE_SECONDS", "600")

        settings = StripeBillingSettings()

        assert settings.secret_key == "sk_test_xquiz"
        assert settings.webhook_secret == "whsec_abc123"
        assert settings.success_url == "https://app.example/success"
        assert settings.cancel_url == "https://app.example/cancel"
        assert settings.webhook_tolerance_seconds == 600

    def test_price_ids_parsed_as_json_dict(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(
            "BILLING_STRIPE_PRICE_IDS",
            '{"PRO": "price_pro_1", "BASIC": "price_basic_1", "ENTERPRISE": "price_ent_1"}',
        )

        settings = StripeBillingSettings()

        assert settings.price_ids == {
            "PRO": "price_pro_1",
            "BASIC": "price_basic_1",
            "ENTERPRISE": "price_ent_1",
        }

    def test_unset_env_gives_empty_defaults(self) -> None:
        settings = StripeBillingSettings()

        assert settings.secret_key == ""
        assert settings.webhook_secret == ""
        assert settings.price_ids == {}
        assert settings.webhook_tolerance_seconds == 300


class TestMockBillingDefault:
    def test_mock_billing_defaults_to_false(self) -> None:
        """Unset BILLING_MOCK_BILLING_ENABLED must select the real adapter.

        This is the fail-closed contract backing F1: with
        ``ENVIRONMENT=production`` and no other billing env vars, bootstrap
        wires ``StripeBillingAdapter`` rather than the mock.
        """
        assert BillingSettings().mock_billing_enabled is False

    def test_mock_billing_explicitly_enabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BILLING_MOCK_BILLING_ENABLED", "true")

        assert BillingSettings().mock_billing_enabled is True
