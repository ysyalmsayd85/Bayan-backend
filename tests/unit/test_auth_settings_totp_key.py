"""Regression tests for ``AuthSettings.TOTP_ENCRYPTION_KEY`` validation.

Previously the production requirement was enforced by a ``field_validator``
that read ``os.environ["ENVIRONMENT"]`` directly, so a production environment
supplied via ``.env`` (or as a constructor kwarg) bypassed the check.  The
``model_validator`` below reads the declared ``ENVIRONMENT`` field instead and
also rejects malformed keys so they can never be silently downgraded to base64.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from config.auth_settings import AuthSettings

_JWT_SECRET = "x" * 40


def _make(**overrides: object) -> AuthSettings:
    return AuthSettings(JWT_SECRET_KEY=_JWT_SECRET, **overrides)


class TestTotpEncryptionKeyValidation:
    def test_valid_hex_key_accepted(self) -> None:
        settings = _make(TOTP_ENCRYPTION_KEY="ab" * 32)
        assert settings.TOTP_ENCRYPTION_KEY == "ab" * 32

    def test_non_hex_key_rejected(self) -> None:
        with pytest.raises(ValidationError, match="hexadecimal"):
            _make(TOTP_ENCRYPTION_KEY="zz" * 32)

    def test_wrong_length_key_rejected(self) -> None:
        with pytest.raises(ValidationError, match="32 bytes"):
            _make(TOTP_ENCRYPTION_KEY="ab" * 16)

    def test_empty_key_allowed_in_development(self) -> None:
        settings = _make(TOTP_ENCRYPTION_KEY="", ENVIRONMENT="development")
        assert settings.TOTP_ENCRYPTION_KEY == ""

    def test_empty_key_rejected_in_production(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Regression: the raw process env has no ENVIRONMENT here, yet the
        # declared field says production — the old validator missed this.
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        with pytest.raises(ValidationError, match="must be set in production"):
            _make(TOTP_ENCRYPTION_KEY="", ENVIRONMENT="production")
