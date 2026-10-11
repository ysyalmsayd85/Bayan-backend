"""TotpEncryptor — AES-256-GCM encryption for TOTP secrets at rest.

C-002: Replaces the insecure base64 encoding with proper AES-256-GCM authenticated
encryption. Falls back to base64 decoding for legacy secrets during migration.
"""

from __future__ import annotations

import base64
import logging
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger(__name__)


class TotpEncryptor:
    """AES-256-GCM encryptor for TOTP secrets.

    If no encryption key is configured, falls back to base64 encoding
    (insecure, for backward compatibility during migration).

    A non-empty but malformed key is *rejected* (``ValueError``) rather than
    silently downgraded to base64: an operator who configures
    ``TOTP_ENCRYPTION_KEY`` expects AES-256-GCM at rest, and a silent downgrade
    would store TOTP secrets unprotected while appearing secure.
    """

    def __init__(self, encryption_key_hex: str = "") -> None:
        self._key: bytes | None = None
        key = encryption_key_hex.strip() if encryption_key_hex else ""
        if key:
            try:
                key_bytes = bytes.fromhex(key)
            except ValueError as exc:
                raise ValueError(
                    "TOTP_ENCRYPTION_KEY is not valid hex; expected 64 hex characters (32 bytes)."
                ) from exc
            if len(key_bytes) != 32:
                raise ValueError(f"TOTP_ENCRYPTION_KEY must decode to exactly 32 bytes, got {len(key_bytes)}.")
            self._key = key_bytes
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
        """Decrypt a TOTP secret. Handles both AES-256-GCM and legacy base64.

        AES-GCM raises :class:`~cryptography.exceptions.InvalidTag` on
        authentication failure — notably for legacy base64 rows written before
        a key was configured.  ``InvalidTag`` is **not** an ``OSError``, so the
        previous ``except OSError`` never fired and legacy secrets raised
        instead of being transparently upgraded.  Catch the real exception
        (plus ``ValueError`` for malformed nonce/ciphertext) before falling
        back to base64.
        """
        raw = base64.b64decode(encrypted.encode())

        if self._key is not None and len(raw) > 12:
            try:
                nonce = raw[:12]
                ciphertext = raw[12:]
                aesgcm = AESGCM(self._key)
                return aesgcm.decrypt(nonce, ciphertext, None).decode()
            except (InvalidTag, ValueError):
                logger.debug("AES decryption failed, trying base64 fallback")

        return base64.b64decode(encrypted.encode()).decode()
