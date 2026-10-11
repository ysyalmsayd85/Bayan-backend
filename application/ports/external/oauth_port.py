"""OAuthPort — outbound port for Google OAuth 2.0 authentication.

BAYAN AUTH MIGRATION — Phase 2.D
─────────────────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True, kw_only=True)
class GoogleUserData:
    """Normalised user data returned from Google's token verification."""

    google_sub: str
    email: str
    email_verified: bool
    name: str
    avatar_url: str | None = None


@runtime_checkable
class GoogleOAuthPort(Protocol):
    """Outbound port: verify Google ID tokens and return user data."""

    async def verify_id_token(self, id_token: str) -> GoogleUserData:
        """Verify a Google-signed ID token and return the user data.

        Raises
        ------
        TokenInvalidError:
            When the token signature is invalid or the token is expired.
        """
        ...
