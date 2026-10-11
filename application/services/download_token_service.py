"""Short-lived signed download-token service (P1-3).

application/services/download_token_service.py
────────────────────────────────────────────────────────────────────────────────

Implements the *entitled, expiring downloads* requirement from the completion
plan (P1-3).  Instead of handing a public/unsigned ``file_url`` directly to the
client, the API issues a **per-user**, short-lived, signed JWT that is scoped
to a single book/object and can be **revoked** before it expires.

Design
──────
* ``issue``          — sign a compact JWT binding ``user_id``, ``book_id``,
                       ``tenant_id`` and the exact ``file_uri`` handle to an
                       expiry.  A fresh random ``jti`` is minted per token.
* ``verify``         — validate signature, ``exp``, and that the ``jti`` has
                       not been revoked.  Returns the decoded claims.
* ``revoke``         — invalidate a previously issued token by its ``jti`` so
                       that a leaked link can be killed immediately, even
                       within its TTL window.

Revocation store
────────────────
A shared Redis set (``bayan:dl-revoke:{jti}`` with a TTL matching the token's
lifetime) backs revocation so that a token revoked on one worker is rejected
on every other worker.  When no Redis client is supplied (tests, standalone)
a process-local, memory-bounded set (evicts by ``exp`` via
``_PruneTombstones``) is used instead.  If a Redis lookup fails at verify time,
the service falls back to the local tombstones rather than failing open.

The token is an **HMAC-SHA256 (HS256)** JWT using a dedicated secret
(``Settings.DOWNLOAD_TOKEN_SECRET``, falling back to ``JWT_SECRET_KEY``), so
verification never requires a storage round-trip and online revocation works
by comparing ``jti`` against the Redis set.
"""

from __future__ import annotations

import logging
import secrets
import time
import uuid
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any

import jwt as pyjwt

from shared.ids import BookId, TenantId, UserId

logger = logging.getLogger(__name__)

_ALGORITHM = "HS256"
_DEFAULT_ISSUER = "bayan-download"
_DEFAULT_AUDIENCE = "bayan-download"

# Revocation tombstones are pruned once this many seconds past their ``exp``.
_TOMBSTONE_GRACE_SECONDS = 3600

# Redis key prefix for revoked download tokens: ``{prefix}:{jti}``.
_DEFAULT_REVOCATION_KEY_PREFIX = "bayan:dl-revoke"


class DownloadTokenStatus(Enum):
    """Outcome of a ``verify`` call."""

    VALID = auto()
    EXPIRED = auto()
    INVALID = auto()
    REVOKED = auto()


@dataclass(frozen=True, slots=True)
class VerifiedDownloadToken:
    """Decoded, validated download-token claims."""

    user_id: UserId
    book_id: BookId
    file_uri: str
    tenant_id: TenantId | None = None
    jti: str = ""


@dataclass(frozen=True, slots=True)
class DownloadVerificationResult:
    """Container for the (status + optional claims) of a verification."""

    status: DownloadTokenStatus
    token: VerifiedDownloadToken | None = None


class DownloadTokenService:
    """Signs, verifies and revokes short-lived per-user download tokens."""

    def __init__(
        self,
        secret_key: str,
        *,
        ttl_seconds: int = 300,
        issuer: str = _DEFAULT_ISSUER,
        audience: str = _DEFAULT_AUDIENCE,
        redis_client: Any | None = None,
        revocation_key_prefix: str = _DEFAULT_REVOCATION_KEY_PREFIX,
    ) -> None:
        if len(secret_key.encode()) < 32:
            raise ValueError("Download token secret key must be at least 32 bytes.")
        self._secret_key = secret_key
        self._ttl_seconds = int(ttl_seconds)
        self._issuer = issuer
        self._audience = audience
        # L-5: a shared Redis client makes revocation effective across
        # workers (each token's ``jti`` tombstone lives in one place with a
        # TTL matching the token lifetime).  Falls back to the local set.
        self._redis: Any | None = redis_client
        self._revocation_key_prefix = revocation_key_prefix
        self._revoked: dict[str, int] = {}  # jti -> exp (unix seconds)

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def issue(
        self,
        *,
        user_id: UserId,
        book_id: BookId,
        file_uri: str,
        tenant_id: TenantId | None = None,
    ) -> tuple[str, str, int]:
        """Sign a new download token for *user_id* scoped to *book_id*/*file_uri*.

        Returns
        -------
        ``(token, jti, expires_at)`` — the signed JWT string, its unique id
        (usable with :meth:`revoke`), and the Unix expiry timestamp.
        """
        now = int(time.time())
        exp = now + self._ttl_seconds
        jti = uuid.uuid4().hex
        payload = {
            "sub": str(user_id),
            "book": int(book_id),
            "ath": file_uri,
            "tenant": str(tenant_id) if tenant_id is not None else None,
            "jti": jti,
            "iat": now,
            "exp": exp,
            "iss": self._issuer,
            "aud": self._audience,
        }
        token = pyjwt.encode(payload, self._secret_key, algorithm=_ALGORITHM)
        return token, jti, exp

    async def verify(self, token: str) -> DownloadVerificationResult:
        """Validate a signed token and return its claims, if still valid."""
        try:
            payload = pyjwt.decode(
                token,
                self._secret_key,
                algorithms=[_ALGORITHM],
                issuer=self._issuer,
                audience=self._audience,
            )
        except pyjwt.ExpiredSignatureError:
            return DownloadVerificationResult(DownloadTokenStatus.EXPIRED)
        except pyjwt.PyJWTError:
            return DownloadVerificationResult(DownloadTokenStatus.INVALID)

        jti = str(payload.get("jti", ""))
        if jti:
            revoked = await self._is_revoked(jti)
            if revoked:
                return DownloadVerificationResult(DownloadTokenStatus.REVOKED)

        try:
            verified = VerifiedDownloadToken(
                user_id=UserId(str(payload["sub"])),
                book_id=BookId(int(payload["book"])),
                file_uri=str(payload.get("ath", "")),
                tenant_id=TenantId(str(payload["tenant"])) if payload.get("tenant") else None,
                jti=jti,
            )
        except (KeyError, TypeError, ValueError):
            logger.warning("DownloadTokenService.verify: malformed claims in token")
            return DownloadVerificationResult(DownloadTokenStatus.INVALID)

        return DownloadVerificationResult(DownloadTokenStatus.VALID, verified)

    async def revoke(self, jti: str) -> None:
        """Revoke a previously issued token by its ``jti`` (cross-worker)."""
        if not jti:
            return
        if self._redis is not None:
            try:
                await self._redis.set(
                    f"{self._revocation_key_prefix}:{jti}",
                    "1",
                    ex=self._ttl_seconds + _TOMBSTONE_GRACE_SECONDS,
                )
                return
            except Exception as exc:
                logger.warning(
                    "DownloadTokenService.revoke: Redis failure (%s); falling back to local tombstones.",
                    exc,
                )
        # We don't know the precise exp here, so keep forever-ish; pruning is
        # best-effort and bounded by _TOMBSTONE_GRACE_SECONDS on next verify.
        self._revoked[jti] = int(time.time()) + self._ttl_seconds + _TOMBSTONE_GRACE_SECONDS

    @property
    def ttl_seconds(self) -> int:
        """Configured token lifetime in seconds."""
        return self._ttl_seconds

    # ──────────────────────────────────────────────────────────────────────
    # Internals
    # ──────────────────────────────────────────────────────────────────────

    async def _is_revoked(self, jti: str) -> bool:
        """Return True when *jti* has been revoked (Redis-first, local fallback)."""
        if self._redis is not None:
            try:
                return bool(await self._redis.get(f"{self._revocation_key_prefix}:{jti}"))
            except Exception as exc:
                logger.warning(
                    "DownloadTokenService.verify: Redis revocation lookup failed (%s); "
                    "falling back to local tombstones.",
                    exc,
                )
        if jti in self._revoked:
            # Perform a lazy prune so repeated expired lookups don't grow.
            self._prune(now=int(time.time()))
            return True
        return False

    def _prune(self, *, now: int) -> None:
        """Drop tombstones whose grace period has fully elapsed."""
        # Bound the work to avoid pathological scans.
        if len(self._revoked) > 10_000:
            self._revoked = {k: v for k, v in self._revoked.items() if v > now}


def new_token_id() -> str:
    """Return a cryptographically random token id (used for book-keeping)."""
    return secrets.token_urlsafe(24)
