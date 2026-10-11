"""Port interface for Telegram Login Widget signature verification.

application/ports/external/telegram_signature_port.py
─────────────────────────────────────────────────────────

Architectural contract
──────────────────────
* This module contains *only* a Protocol and its supporting data type.
* Zero infrastructure imports (no hmac, hashlib, …).
* The concrete adapter (``TelegramSignatureAdapter``) lives in
  ``infrastructure/adapters/`` and references this interface —
  never the reverse.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True, kw_only=True)
class TelegramAuthData:
    """Verified Telegram login widget data."""

    telegram_id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None
    auth_date: int = 0


@runtime_checkable
class TelegramSignaturePort(Protocol):
    """Structural sub-type for verifying Telegram login widget signatures.

    Implementations compute the HMAC-SHA256 check per the Telegram
    Login Widget spec.  Use-cases depend on this Protocol; adapters
    implement it.
    """

    def verify(
        self,
        data: dict[str, str],
        *,
        max_age_seconds: int | None = None,
    ) -> TelegramAuthData | None:
        """Verify Telegram login widget callback data.

        Returns ``TelegramAuthData`` on success, ``None`` on failure.
        """
        ...
