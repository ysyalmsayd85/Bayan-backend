"""Port interface for password/secret hashing.

application/ports/external/password_hasher_port.py
──────────────────────────────────────────────────────

Architectural contract
──────────────────────
* This module contains *only* a Protocol and its supporting types.
* Zero infrastructure imports (no argon2, bcrypt, …).
* The concrete adapter (``Argon2Hasher``) lives in ``infrastructure/adapters/``
  and references this interface — never the reverse.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class PasswordHasherPort(Protocol):
    """Structural sub-type for password / secret hashing.

    Use-cases depend on this Protocol; infrastructure adapters
    implement it.  The ``@runtime_checkable`` decorator allows
    ``isinstance(adapter, PasswordHasherPort)`` checks in tests
    and wiring code without importing concrete types.
    """

    def hash(self, value: str) -> str:
        """Hash *value* and return the encoded hash string."""
        ...

    def verify(self, hashed: str, raw: str) -> bool:
        """Verify *raw* against *hashed*.  Returns ``True`` on match."""
        ...

    def needs_rehash(self, hashed: str) -> bool:
        """Check if *hashed* was created with outdated parameters."""
        ...

    def generate_token(self, *, length: int = 32) -> str:
        """Generate a cryptographically secure random token."""
        ...
