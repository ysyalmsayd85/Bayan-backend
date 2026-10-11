"""Regression tests for F-03 — TOTP secrets encrypted at rest (C-002).

When a keyed ``TotpEncryptor`` is injected (as ``bootstrap_auth`` now does),
``Setup2faUseCase`` must store AES-256-GCM ciphertext — not a base64 secret —
while ``Verify2faLoginUseCase`` must still be able to validate against it.
"""

from __future__ import annotations

import base64
import os
from unittest.mock import AsyncMock, MagicMock

import pyotp
import pytest

from application.use_cases.auth.issue_session_use_case import IssueSessionOutput
from application.use_cases.auth.setup_2fa_use_case import Setup2faInput, Setup2faUseCase
from application.use_cases.auth.verify_2fa_login_use_case import (
    Verify2faLoginInput,
    Verify2faLoginUseCase,
)
from domain.entities.user import User
from domain.entities.user_totp import UserTotp
from domain.value_objects.user_status import UserStatus
from infrastructure.adapters.totp_encryptor import TotpEncryptor
from shared.ids import mk_tenant_id, mk_user_id
from shared.result import Ok

# 32-byte (64 hex char) AES-256 key, as validated by
# config/auth_settings.py:108-118 in production.
TEST_KEY = "00" * 32


def _make_user() -> User:
    return User(
        tenant_id=mk_tenant_id(),
        id=mk_user_id(),
        display_name="2FA User",
        email="2fa@example.com",
        email_verified=True,
        status=UserStatus.ACTIVE,
    )


class TestTotpSecretEncryptedAtRest:
    async def test_setup2fa_stores_aes_encrypted_secret(self) -> None:
        user = _make_user()
        user_repo = AsyncMock()
        user_repo.get_by_id.return_value = Ok(user)
        totp_repo = AsyncMock()
        totp_repo.get_by_user_id.return_value = Ok(None)
        totp_repo.save.return_value = Ok(None)
        recovery_code_repo = AsyncMock()
        recovery_code_repo.delete_all_for_user.return_value = Ok(None)
        recovery_code_repo.create_many.return_value = Ok(None)
        hasher = MagicMock()
        hasher.hash.return_value = "hashed-recovery-code"

        keyed = TotpEncryptor(TEST_KEY)
        assert keyed.is_aes_available is True

        uc = Setup2faUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            user_repo=user_repo,
            hasher=hasher,
            encryptor=keyed,
        )
        result = await uc(Setup2faInput(user_id=user.id))
        assert result.is_ok()

        saved = totp_repo.save.call_args[0][0]
        stored = saved.secret_encrypted

        # Round-trips through the keyed encryptor to a valid base32 secret.
        secret = keyed.decrypt(stored)
        assert keyed.decrypt(stored) == secret
        pyotp.TOTP(secret).now()  # must be a usable TOTP secret

        # Not plaintext-at-rest.
        raw = base64.b64decode(stored.encode())
        assert raw != secret.encode()  # stored bytes != plaintext secret bytes

        # Not the legacy base64 encoding (which the unkeyed path could read).
        assert stored != base64.b64encode(secret.encode()).decode()

    async def test_verify2fa_login_validates_keyed_ciphertext(self) -> None:
        secret = pyotp.random_base32()
        keyed = TotpEncryptor(TEST_KEY)

        totp = UserTotp(
            user_id=mk_user_id(),
            secret_encrypted=keyed.encrypt(secret),
            enabled=True,
        )

        totp_repo = AsyncMock()
        totp_repo.get_by_user_id.return_value = Ok(totp)
        recovery_code_repo = AsyncMock()
        recovery_code_repo.get_unused_by_user_id.return_value = Ok([])

        session = MagicMock()
        session.tenant_id = "tenant_123"
        issue_session = AsyncMock()
        issue_session.return_value = Ok(
            IssueSessionOutput(
                session=session,
                access_token="access_token",
                refresh_token="refresh_token",
                expires_in=900,
            )
        )

        uc = Verify2faLoginUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            issue_session_use_case=issue_session,
            hasher=MagicMock(),
            encryptor=keyed,
        )
        current_code = pyotp.TOTP(secret).now()
        result = await uc(Verify2faLoginInput(user_id=totp.user_id, code=current_code))
        assert result.is_ok()
        output = result.unwrap()
        assert output.access_token == "access_token"
        assert output.refresh_token == "refresh_token"

    async def test_without_key_falls_back_to_base64(self) -> None:
        unkeyed = TotpEncryptor("")
        assert unkeyed.is_aes_available is False
        secret = pyotp.random_base32()
        encoded = unkeyed.encrypt(secret)
        assert encoded == base64.b64encode(secret.encode()).decode()
        assert unkeyed.decrypt(encoded) == secret


class TestTotpEncryptorKeyValidation:
    """A configured-but-malformed key must fail loudly, never downgrade silently."""

    def test_invalid_hex_key_raises(self) -> None:
        with pytest.raises(ValueError, match="valid hex"):
            TotpEncryptor("not-a-hex-key")

    def test_wrong_length_key_raises(self) -> None:
        with pytest.raises(ValueError, match="32 bytes"):
            TotpEncryptor("00" * 16)

    def test_whitespace_only_key_is_treated_as_unset(self) -> None:
        enc = TotpEncryptor("   ")
        assert enc.is_aes_available is False

    def test_valid_key_enables_aes(self) -> None:
        assert TotpEncryptor(TEST_KEY).is_aes_available is True


class TestLegacyBase64Migration:
    """Legacy base64 rows must still decrypt once a key is configured.

    AES-GCM raises :class:`cryptography.exceptions.InvalidTag` (not an
    ``OSError``) on a legacy row; the old ``except OSError`` never fired, so
    enabling ``TOTP_ENCRYPTION_KEY`` broke every pre-existing secret.
    """

    def test_keyed_decrypt_reads_legacy_base64(self) -> None:
        keyed = TotpEncryptor(TEST_KEY)
        secret = pyotp.random_base32()
        legacy = base64.b64encode(secret.encode()).decode()
        assert keyed.decrypt(legacy) == secret

    def test_keyed_roundtrip(self) -> None:
        keyed = TotpEncryptor(TEST_KEY)
        secret = pyotp.random_base32()
        assert keyed.decrypt(keyed.encrypt(secret)) == secret


class TestBackwardCompatibilityWithExistingData:
    """Existing production rows must keep working after the hardening change.

    No key rotation is performed: the AES key material and on-disk layout
    (``base64(nonce[12] || ciphertext)``) are unchanged, so ciphertext written
    by the previous implementation decrypts with the new class.
    """

    @staticmethod
    def _old_implementation_encrypt(key_hex: str, secret: str) -> str:
        """Encode exactly as the *previous* TotpEncryptor did (same primitives)."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        key = bytes.fromhex(key_hex)
        nonce = os.urandom(12)
        ct = AESGCM(key).encrypt(nonce, secret.encode(), None)
        return base64.b64encode(nonce + ct).decode()

    def test_reads_ciphertext_written_by_previous_implementation(self) -> None:
        secret = pyotp.random_base32()
        stored = self._old_implementation_encrypt(TEST_KEY, secret)
        assert TotpEncryptor(TEST_KEY).decrypt(stored) == secret

    def test_reads_legacy_base64_written_before_key_was_configured(self) -> None:
        # Data written by a *pre-key* deployment (plain base64).
        secret = pyotp.random_base32()
        legacy = base64.b64encode(secret.encode()).decode()
        assert TotpEncryptor(TEST_KEY).decrypt(legacy) == secret

    def test_key_with_surrounding_whitespace_is_equivalent(self) -> None:
        # An env value like " <hex>\n" must map to the same 32 key bytes, so
        # rows written with the clean key still decrypt.
        secret = pyotp.random_base32()
        stored = TotpEncryptor(TEST_KEY).encrypt(secret)
        assert TotpEncryptor(f"  {TEST_KEY}\n").decrypt(stored) == secret
