"""TotpEncryptor — AES-256-GCM encryption for TOTP secrets at rest.

C-002: Replaces the insecure base64 encoding with proper AES-256-GCM authenticated
encryption. Falls back to base64 decoding for legacy secrets during migration.
"""

from __future__ import annotations

import base64
import logging
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger(__name__)


class TotpEncryptor:
    """AES-256-GCM encryptor for TOTP secrets.

    If no encryption key is configured, falls back to base64 encoding
    (insecure, for backward compatibility during migration).
    """

    def __init__(self, encryption_key_hex: str = "") -> None:
        self._key: bytes | None = None
        if encryption_key_hex:
            try:
                key_bytes = bytes.fromhex(encryption_key_hex)
                if len(key_bytes) != 32:
                    logger.warning(
                        "TOTP_ENCRYPTION_KEY must be 32 bytes (64 hex chars), got %d bytes. Falling back to base64.",
                        len(key_bytes),
                    )
                else:
                    self._key = key_bytes
            except ValueError:
                logger.warning("TOTP_ENCRYPTION_KEY is not valid hex. Falling back to base64.")
        else:
            logger.warning(
                "TOTP_ENCRYPTION_KEY is not set — TOTP secrets are stored as base64. "
                "Set TOTP_ENCRYPTION_KEY in production for AES-256-GCM encryption."
            )

    @property
    def is_aes_available(self) -> bool:
        return self._key is not None

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a TOTP secret. Returns base64-encoded ciphertext with nonce prefix."""
        if self._key is None:
            logger.debug("TOTP encrypt: no AES key — falling back to base64 encoding")
            return base64.b64encode(plaintext.encode()).decode()

        nonce = os.urandom(12)
        aesgcm = AESGCM(self._key)
        ciphertext = aesgcm.encrypt(nonce, plaintext.encode(), None)
        return base64.b64encode(nonce + ciphertext).decode()

    def decrypt(self, encrypted: str) -> str:
        """Decrypt a TOTP secret. Handles both AES-256-GCM and legacy base64."""
        raw = base64.b64decode(encrypted.encode())

        if self._key is not None and len(raw) > 12:
            try:
                nonce = raw[:12]
                ciphertext = raw[12:]
                aesgcm = AESGCM(self._key)
                return aesgcm.decrypt(nonce, ciphertext, None).decode()
            except OSError:
                logger.debug("AES decryption failed, trying base64 fallback")

        return base64.b64decode(encrypted.encode()).decode()
