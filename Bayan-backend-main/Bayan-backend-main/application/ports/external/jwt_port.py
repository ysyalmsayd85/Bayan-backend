"""JwtPort — outbound port for JWT signing and verification.

BAYAN AUTH MIGRATION — Phase 2.D
─────────────────────────────────
Abstracts the JWT implementation so use cases never import PyJWT directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from shared.ids import UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class JwtClaims:
    """Standard claims carried in an access token."""

    sub: str  # UserId as string
    exp: int  # Unix timestamp
    iat: int  # Issued-at timestamp
    session_id: str  # SessionId for revocation
    jti: str = ""  # H-001: Unique token identifier for blacklisting
    tenant_id: str | None = None  # TenantId for multi-tenant isolation
    iss: str | None = None  # Issuer
    aud: str | None = None  # Audience
    scopes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True, kw_only=True)
class RefreshTokenClaims:
    """Claims carried in a refresh token (JWT with sid + typ: refresh)."""

    sid: str  # SessionId
    exp: int  # Unix timestamp
    iat: int  # Issued-at timestamp
    iss: str | None = None
    aud: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ChallengeTokenClaims:
    """Claims carried in a 2FA challenge token (JWT with typ: 2fa_challenge)."""

    sub: str  # UserId as string
    exp: int  # Unix timestamp
    iat: int  # Issued-at timestamp
    purpose: str = "2fa_challenge"
    jti: str = ""  # F-001: unique challenge id (anti-replay)
    device: str | None = None  # F-001: device fingerprint for challenge binding


@runtime_checkable
class JwtPort(Protocol):
    """Outbound port: sign and verify JWT tokens."""

    @property
    def access_token_ttl_seconds(self) -> int:
        """TTL for access tokens in seconds."""
        ...

    async def sign_access_token(
        self,
        user_id: UserId,
        session_id: str,
        *,
        scopes: list[str] | None = None,
        tenant_id: str | None = None,
    ) -> str:
        """Create a signed JWT access token for *user_id*.

        Parameters
        ----------
        user_id:
            The central user identifier.
        session_id:
            The session id this token belongs to (for revocation).
        scopes:
            Optional list of permission scopes to embed.
        tenant_id:
            Optional tenant identifier for multi-tenant isolation.

        Returns
        -------
        str
            The signed JWT string.
        """
        ...

    async def sign_refresh_token(self, session_id: str) -> str:
        """Create a signed JWT refresh token carrying *session_id* as ``sid``.

        The token carries ``typ: "refresh"`` and a longer expiry than access tokens.
        Returns the signed JWT string.
        """
        ...

    async def sign_challenge_token(
        self,
        user_id: UserId,
        purpose: str = "2fa_challenge",
        device: str | None = None,
    ) -> str:
        """Create a signed short-lived challenge token for *user_id*.

        Used for 2FA login challenges. Expires in 5 minutes.
        The token carries ``typ: purpose`` and ``sub: user_id``, plus a
        unique ``jti`` and a ``device`` claim so a stolen challenge token
        cannot be replayed from a different client (F-001 / 5.6.3).
        """
        ...

    async def verify_refresh_token(self, token: str) -> RefreshTokenClaims:
        """Verify and decode a refresh token.

        Returns
        -------
        RefreshTokenClaims:
            The decoded claims (sid, exp, iat).

        Raises
        ------
        TokenExpiredError:
            When the token has expired.
        TokenInvalidError:
            When the signature is invalid or the token is malformed.
        """
        ...

    async def verify_access_token(self, token: str) -> JwtClaims:
        """Verify and decode *token*.

        Returns
        -------
        JwtClaims:
            The decoded claims.

        Raises
        ------
        TokenExpiredError:
            When the token has expired.
        TokenInvalidError:
            When the signature is invalid or the token is malformed.
        """
        ...

    async def verify_challenge_token(
        self,
        token: str,
        device: str | None = None,
    ) -> ChallengeTokenClaims:
        """Verify and decode a challenge token.

        Returns
        -------
        ChallengeTokenClaims:
            The decoded claims (sub, exp, iat, purpose).

        Raises
        ------
        TokenExpiredError:
            When the token has expired.
        TokenInvalidError:
            When the signature is invalid or the token is malformed — or when
            the presented ``device`` fingerprint does not match the token's.
        """
        ...
