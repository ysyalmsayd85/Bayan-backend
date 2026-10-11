"""JWT signing and verification adapter.

BAYAN AUTH MIGRATION — Phase 5, Batch 5.A
──────────────────────────────────────────
Implements ``JwtPort`` using PyJWT with HS256.
Supports access token creation and verification with standard claim validation.

SECURITY & PERFORMANCE FIXES
────────────────────────────
C-003 (M-003): Synchronous PyJWT calls wrapped in ``asyncio.get_event_loop().run_in_executor()``
               to prevent blocking the async event loop under load.
M-002: ``iss`` (issuer) and ``aud`` (audience) claims added to all tokens.
M-006: ``tenant_id`` claim added to tokens for multi-tenant propagation.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import time
import uuid

import jwt as pyjwt

from application.ports.external.jwt_port import (
    ChallengeTokenClaims,
    JwtClaims,
    JwtPort,
    RefreshTokenClaims,
)
from application.ports.external.token_store_port import TokenStorePort
from shared.errors import TokenExpiredError, TokenInvalidError
from shared.ids import UserId

logger = logging.getLogger(__name__)

_DEFAULT_ISSUER = "bayan-api"
_DEFAULT_AUDIENCE = "bayan-api"

_DEFAULT_REFRESH_EXPIRE_DAYS = 7
_CHALLENGE_TOKEN_EXPIRE_SECONDS = 300  # 5 minutes


def _device_fingerprint(user_agent: str) -> str:
    """Stable, unidentifiable fingerprint of the client (F-001 / 5.6.3).

    Only the first 16 hex chars of the SHA-256 digest are stored in the
    token, so the full user-agent is not exposed inside the JWT.
    """
    return hashlib.sha256(user_agent.encode("utf-8")).hexdigest()[:16]


class JwtAdapter(JwtPort):
    """PyJWT-based implementation of ``JwtPort``.

    Uses the HMAC-SHA256 (HS256) algorithm by default.
    """

    def __init__(
        self,
        secret_key: str,
        *,
        algorithm: str = "HS256",
        access_token_expire_minutes: int = 15,
        refresh_token_expire_days: int = _DEFAULT_REFRESH_EXPIRE_DAYS,
        challenge_token_expire_seconds: int = _CHALLENGE_TOKEN_EXPIRE_SECONDS,
        issuer: str = _DEFAULT_ISSUER,
        audience: str = _DEFAULT_AUDIENCE,
        token_blacklist: TokenStorePort | None = None,
    ) -> None:
        if len(secret_key.encode()) < 32:
            raise ValueError("JWT secret key must be at least 32 bytes.")
        self._secret_key = secret_key
        self._algorithm = algorithm
        self._access_token_expire_seconds = access_token_expire_minutes * 60
        self._refresh_token_expire_seconds = refresh_token_expire_days * 86400
        self._challenge_token_expire_seconds = challenge_token_expire_seconds
        self._issuer = issuer
        self._audience = audience
        self._token_blacklist = token_blacklist

    @property
    def access_token_ttl_seconds(self) -> int:
        return self._access_token_expire_seconds

    async def sign_access_token(
        self,
        user_id: UserId,
        session_id: str,
        *,
        scopes: list[str] | None = None,
        tenant_id: str | None = None,
    ) -> str:
        now = int(time.time())
        jti = secrets.token_hex(16)
        payload = {
            "sub": str(user_id),
            "session_id": session_id,
            "jti": jti,
            "iat": now,
            "exp": now + self._access_token_expire_seconds,
            "iss": self._issuer,
            "aud": self._audience,
        }
        if tenant_id is not None:
            payload["tenant_id"] = str(tenant_id)
        if scopes:
            payload["scopes"] = scopes

        loop = asyncio.get_event_loop()
        token = await loop.run_in_executor(
            None,
            lambda: pyjwt.encode(
                payload,
                self._secret_key,
                algorithm=self._algorithm,
            ),
        )
        return token if isinstance(token, str) else token.decode()

    async def sign_refresh_token(self, session_id: str) -> str:
        now = int(time.time())
        payload = {
            "jti": secrets.token_hex(16),
            "sid": session_id,
            "typ": "refresh",
            "iat": now,
            "exp": now + self._refresh_token_expire_seconds,
            "iss": self._issuer,
            "aud": self._audience,
        }
        loop = asyncio.get_event_loop()
        token = await loop.run_in_executor(
            None,
            lambda: pyjwt.encode(
                payload,
                self._secret_key,
                algorithm=self._algorithm,
            ),
        )
        return token if isinstance(token, str) else token.decode()

    async def verify_refresh_token(self, token: str) -> RefreshTokenClaims:
        loop = asyncio.get_event_loop()
        try:
            payload = await loop.run_in_executor(
                None,
                lambda: pyjwt.decode(
                    token,
                    self._secret_key,
                    algorithms=[self._algorithm],
                    issuer=self._issuer,
                    audience=self._audience,
                    options={
                        "require": ["sid", "exp", "iat", "typ"],
                    },
                ),
            )
        except pyjwt.ExpiredSignatureError:
            raise TokenExpiredError(
                "JWT refresh token has expired.",
                code="auth.token_expired",
            ) from None
        except pyjwt.InvalidTokenError as exc:
            raise TokenInvalidError(
                f"Invalid refresh token: {exc}",
                code="auth.token_invalid",
            ) from exc

        return RefreshTokenClaims(
            sid=str(payload["sid"]),
            exp=int(payload["exp"]),
            iat=int(payload["iat"]),
            iss=str(payload["iss"]) if payload.get("iss") else None,
            aud=str(payload["aud"]) if payload.get("aud") else None,
        )

    async def verify_access_token(self, token: str) -> JwtClaims:
        loop = asyncio.get_event_loop()
        try:
            payload = await loop.run_in_executor(
                None,
                lambda: pyjwt.decode(
                    token,
                    self._secret_key,
                    algorithms=[self._algorithm],
                    issuer=self._issuer,
                    audience=self._audience,
                    options={
                        "require": ["sub", "exp", "iat", "session_id"],
                    },
                ),
            )
        except pyjwt.ExpiredSignatureError:
            raise TokenExpiredError(
                "JWT access token has expired.",
                code="auth.token_expired",
            ) from None
        except pyjwt.InvalidTokenError as exc:
            raise TokenInvalidError(
                f"Invalid JWT token: {exc}",
                code="auth.token_invalid",
            ) from exc

        # H-001: Check token blacklist
        jti = str(payload.get("jti", ""))
        if jti and self._token_blacklist is not None:
            blacklisted = await self._token_blacklist.get(f"blacklist:{jti}")
            if blacklisted is not None:
                raise TokenInvalidError(
                    "Access token has been revoked.",
                    code="auth.token_revoked",
                )

        return JwtClaims(
            sub=str(payload["sub"]),
            exp=int(payload["exp"]),
            iat=int(payload["iat"]),
            session_id=str(payload["session_id"]),
            jti=jti,
            tenant_id=str(payload["tenant_id"]) if payload.get("tenant_id") else None,
            iss=str(payload["iss"]) if payload.get("iss") else None,
            aud=str(payload["aud"]) if payload.get("aud") else None,
            scopes=list(payload.get("scopes", [])),
        )

    async def sign_challenge_token(
        self,
        user_id: UserId,
        purpose: str = "2fa_challenge",
        device: str | None = None,
    ) -> str:
        now = int(time.time())
        # F-001 (5.6.3): a unique jti plus a device fingerprint bind the
        # challenge so a stolen token cannot be replayed from another client.
        payload = {
            "jti": uuid.uuid4().hex,
            "sub": str(user_id),
            "iat": now,
            "exp": now + self._challenge_token_expire_seconds,
            "iss": self._issuer,
            "aud": self._audience,
            "typ": purpose,
        }
        if device:
            payload["device"] = _device_fingerprint(device)
        loop = asyncio.get_event_loop()
        token = await loop.run_in_executor(
            None,
            lambda: pyjwt.encode(
                payload,
                self._secret_key,
                algorithm=self._algorithm,
            ),
        )
        return token if isinstance(token, str) else token.decode()

    async def verify_challenge_token(
        self,
        token: str,
        device: str | None = None,
    ) -> ChallengeTokenClaims:
        loop = asyncio.get_event_loop()
        try:
            payload = await loop.run_in_executor(
                None,
                lambda: pyjwt.decode(
                    token,
                    self._secret_key,
                    algorithms=[self._algorithm],
                    issuer=self._issuer,
                    audience=self._audience,
                    options={
                        "require": ["sub", "exp", "iat", "typ", "jti"],
                    },
                ),
            )
        except pyjwt.ExpiredSignatureError:
            raise TokenExpiredError(
                "2FA challenge token has expired.",
                code="auth.token_expired",
            ) from None
        except pyjwt.InvalidTokenError as exc:
            raise TokenInvalidError(
                f"Invalid 2FA challenge token: {exc}",
                code="auth.token_invalid",
            ) from exc

        # F-001 (5.6.3): the challenge is bound to the client device that
        # initiated login; a token presented from a different client is invalid.
        if device is not None:
            token_device = payload.get("device")
            if token_device and token_device != _device_fingerprint(device):
                raise TokenInvalidError(
                    "2FA challenge token bound to a different device.",
                    code="auth.token_invalid",
                )

        return ChallengeTokenClaims(
            sub=str(payload["sub"]),
            exp=int(payload["exp"]),
            iat=int(payload["iat"]),
            purpose=str(payload.get("typ", "2fa_challenge")),
            jti=str(payload.get("jti", "")),
            device=str(payload["device"]) if payload.get("device") else None,
        )
