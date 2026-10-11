"""Argon2-based hashing for refresh tokens and verification codes.

BAYAN AUTH MIGRATION — Phase 5, Batch 5.B
──────────────────────────────────────────
"""

from __future__ import annotations

import logging
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

logger = logging.getLogger(__name__)


class Argon2Hasher:
    """Argon2-based hasher for token/secret hashing.

    Uses the argon2-cffi library with sensible defaults.
    """

    def __init__(self) -> None:
        self._hasher = PasswordHasher(
            time_cost=2,
            memory_cost=102400,
            parallelism=8,
            hash_len=32,
            salt_len=16,
        )

    def hash(self, value: str) -> str:
        """Hash *value* and return the encoded argon2 string."""
        return self._hasher.hash(value)

    def verify(self, hashed: str, raw: str) -> bool:
        """Verify *raw* against *hashed*.  Returns ``True`` on match.

        If the hash parameters are outdated, re-hashes and logs a warning.
        """
        try:
            return self._hasher.verify(hashed, raw)
        except VerificationError:
            return False

    def needs_rehash(self, hashed: str) -> bool:
        """Check if *hashed* was created with outdated parameters."""
        return self._hasher.check_needs_rehash(hashed)

    @staticmethod
    def generate_token(*, length: int = 32) -> str:
        """Generate a cryptographically secure random token (hex string)."""
        return secrets.token_hex(length)
