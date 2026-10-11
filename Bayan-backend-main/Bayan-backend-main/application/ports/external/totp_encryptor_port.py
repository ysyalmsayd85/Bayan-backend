"""Port interface for TOTP secret encryption at rest.

application/ports/external/totp_encryptor_port.py
─────────────────────────────────────────────────────

Architectural contract
──────────────────────
* This module contains *only* a Protocol.
* Zero infrastructure imports (no cryptography, base64, …).
* The concrete adapter (``TotpEncryptor``) lives in
  ``infrastructure/adapters/`` and references this interface —
  never the reverse.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class TotpEncryptorPort(Protocol):
    """Structural sub-type for encrypting / decrypting TOTP secrets.

    Implementations handle AES-256-GCM (preferred) or base64
    fallback.  Use-cases never need to know the scheme.
    """

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a TOTP secret.  Returns encoded ciphertext."""
        ...

    def decrypt(self, encrypted: str) -> str:
        """Decrypt a TOTP secret.  Handles all configured schemes."""
        ...

    @property
    def is_aes_available(self) -> bool:
        """``True`` when AES-256-GCM encryption is active."""
        ...
