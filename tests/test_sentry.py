"""Tests for shared/sentry.py — Sentry initialisation lifecycle."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from shared.sentry import (
    _HAS_SENTRY,
    _PII_SENSITIVE_KEYS,
    _make_before_send,
    _scrub_dict,
    init_sentry,
    sentry_shutdown,
)


class TestInitSentry:
    def test_no_dsn_skips_init(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO")
        init_sentry(dsn=None)
        assert "SENTRY_DSN not set" in caplog.text

    def test_empty_dsn_skips_init(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO")
        init_sentry(dsn="")
        assert "SENTRY_DSN not set" in caplog.text

    @patch("shared.sentry._HAS_SENTRY", False)
    def test_sentry_not_installed_warns(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("WARNING")
        init_sentry(dsn="https://key@o0.ingest.sentry.io/123")
        assert "sentry-sdk not installed" in caplog.text

    @patch("shared.sentry.sentry_sdk")
    def test_happy_path_init(self, mock_sdk, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO")
        init_sentry(
            dsn="https://key@o0.ingest.sentry.io/123",
            service_name="bayan-worker",
            environment="staging",
            traces_sample_rate=0.5,
        )
        mock_sdk.init.assert_called_once()
        assert "Initialised" in caplog.text

    @patch("shared.sentry.sentry_sdk")
    def test_environment_fallback_to_env(self, mock_sdk, monkeypatch) -> None:
        monkeypatch.setenv("SENTRY_ENVIRONMENT", "ci")
        init_sentry(dsn="https://key@o0.ingest.sentry.io/123")
        call_kwargs = mock_sdk.init.call_args[1]
        assert call_kwargs["environment"] == "ci"

    @patch("shared.sentry.sentry_sdk")
    def test_dsn_falls_back_to_settings(self, mock_sdk) -> None:
        # The worker/bot entrypoints call init_sentry() without a DSN and never
        # load .env; a DSN configured only in .env must still be picked up.
        fake_settings = SimpleNamespace(
            SENTRY_DSN="https://key@o0.ingest.sentry.io/999",
            SENTRY_ENVIRONMENT="production",
        )
        with patch("config.settings.get_settings", return_value=fake_settings):
            init_sentry()
        mock_sdk.init.assert_called_once()
        call_kwargs = mock_sdk.init.call_args[1]
        assert call_kwargs["dsn"] == "https://key@o0.ingest.sentry.io/999"
        assert call_kwargs["environment"] == "production"

    @patch("shared.sentry.sentry_sdk")
    def test_settings_fallback_failure_is_non_fatal(self, mock_sdk, caplog) -> None:
        caplog.set_level("INFO")
        with patch("config.settings.get_settings", side_effect=RuntimeError("no env")):
            init_sentry()
        mock_sdk.init.assert_not_called()
        assert "SENTRY_DSN not set" in caplog.text

    @patch("shared.sentry.sentry_sdk")
    def test_service_tag_set(self, mock_sdk, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO")
        init_sentry(dsn="https://key@o0.ingest.sentry.io/123", service_name="bayan-api")
        mock_sdk.set_tag.assert_called_once_with("service", "bayan-api")

    @patch("shared.sentry.sentry_sdk")
    def test_scrub_pii_disables_default_pii(self, mock_sdk) -> None:
        init_sentry(dsn="https://key@o0.ingest.sentry.io/123", scrub_pii=True)
        call_kwargs = mock_sdk.init.call_args[1]
        assert call_kwargs["send_default_pii"] is False
        assert call_kwargs["before_send"] is not None

    @patch("shared.sentry.sentry_sdk")
    def test_scrub_pii_false_keeps_default_pii(self, mock_sdk) -> None:
        init_sentry(dsn="https://key@o0.ingest.sentry.io/123", scrub_pii=False)
        call_kwargs = mock_sdk.init.call_args[1]
        assert call_kwargs["send_default_pii"] is True
        assert call_kwargs["before_send"] is None


class TestPiiScrubbing:
    def test_scrub_sensitive_keys(self) -> None:
        assert _scrub_dict({"email": "a@b.c", "safe": 1}) == {"email": "[FILTERED]", "safe": 1}

    def test_scrub_is_case_insensitive(self) -> None:
        assert _scrub_dict({"Email": "a@b.c"}) == {"Email": "[FILTERED]"}

    def test_scrub_nested_dicts(self) -> None:
        assert _scrub_dict({"user": {"email": "a@b.c", "id": 7}}) == {"user": {"email": "[FILTERED]", "id": 7}}

    def test_scrub_leaves_non_string_keys(self) -> None:
        assert _scrub_dict({1: "value"}) == {1: "value"}

    def test_make_before_send_none_when_disabled(self) -> None:
        assert _make_before_send(scrub_pii=False) is None

    def test_before_send_scrubs_user_and_request(self) -> None:
        hook = _make_before_send(scrub_pii=True)
        assert hook is not None
        event = {
            "user": {"email": "a@b.c", "id": "u-1"},
            "request": {"headers": {"authorization": "Bearer x", "accept": "*/*"}},
            "contexts": {"trace": {"trace_id": "abc"}},
        }
        out = hook(event, {})
        assert out["user"] == {"email": "[FILTERED]", "id": "u-1"}
        assert out["request"]["headers"] == {"authorization": "[FILTERED]", "accept": "*/*"}
        assert out["contexts"]["trace"]["trace_id"] == "abc"

    def test_sensitive_keys_are_lowercase(self) -> None:
        assert frozenset(k.lower() for k in _PII_SENSITIVE_KEYS) == _PII_SENSITIVE_KEYS
        assert "email" in _PII_SENSITIVE_KEYS

    def test_api_and_encryption_keys_are_scrubbed(self) -> None:
        for key in ("api_key", "client_secret", "encryption_key", "totp_secret", "private_key"):
            assert key in _PII_SENSITIVE_KEYS
            assert _scrub_dict({key: "leak"}) == {key: "[FILTERED]"}


class TestSentryShutdown:
    @patch("shared.sentry._HAS_SENTRY", False)
    def test_noop_when_not_installed(self) -> None:
        sentry_shutdown()

    @patch("shared.sentry.sentry_sdk")
    def test_flush_called(self, mock_sdk) -> None:
        sentry_shutdown()
        mock_sdk.flush.assert_called_once()


class TestModuleConstants:
    def test_has_sentry_is_bool(self) -> None:
        assert isinstance(_HAS_SENTRY, bool)
