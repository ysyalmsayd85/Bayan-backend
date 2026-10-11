"""Google OAuth 2.0 ID token verification adapter.

BAYAN AUTH MIGRATION — Phase 5, Batch 5.C
──────────────────────────────────────────
Implements ``GoogleOAuthPort`` using joserfc (replacing deprecated authlib.jose)
+ Google's public key endpoints.

SECURITY FIX: C-001
───────────────────
- Public key cache now has a 24-hour TTL, after which keys are re-fetched.
- The ``kid`` header is validated: if ``kid`` is missing from the JWT header,
  verification is rejected (prevents ``jwt.decode(key=None)``).
- On cache miss for a given ``kid``, the adapter fetches fresh keys immediately
  and retries lookup before rejecting.
"""

from __future__ import annotations

import base64
import json
import logging
import time

import httpx
from joserfc import jwt
from joserfc.errors import BadSignatureError, ExpiredTokenError, InvalidClaimError
from joserfc.jwk import import_key as jwk_import_key

from application.ports.external.oauth_port import GoogleOAuthPort, GoogleUserData
from shared.errors import TokenInvalidError

logger = logging.getLogger(__name__)

_GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_CACHE_TTL_SECONDS: int = 86400  # 24 hours


def _decode_jwt_header(token: str) -> dict:
    """Decode the header segment of a JWT without cryptographic verification."""
    header_b64 = token.split(".")[0]
    padding = 4 - len(header_b64) % 4
    if padding != 4:
        header_b64 += "=" * padding
    return json.loads(base64.urlsafe_b64decode(header_b64))


class GoogleOAuthAdapter(GoogleOAuthPort):
    """joserfc-based Google ID token verifier.

    Fetches Google's public keys on first verification and caches them
    in-memory for subsequent calls.  The cache is refreshed after 24 hours
    to ensure Google's periodic key rotations are picked up.
    """

    def __init__(
        self,
        client_id: str,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._client_id = client_id
        self._http_client = http_client or httpx.AsyncClient()
        self._public_keys: dict[str, object] | None = None
        self._cache_expiry: float = 0.0

    async def _fetch_public_keys(self, force: bool = False) -> dict[str, object]:
        """Fetch and parse Google's current OAuth public keys.

        Caches the result in-memory for ``_CACHE_TTL_SECONDS`` (24 h).
        Pass ``force=True`` to bypass the TTL check and re-fetch immediately.
        """
        if not force and self._public_keys is not None and time.monotonic() < self._cache_expiry:
            return self._public_keys

        response = await self._http_client.get(_GOOGLE_CERTS_URL)
        response.raise_for_status()
        data = response.json()

        keys: dict[str, object] = {}
        for key_data in data.get("keys", []):
            key = jwk_import_key(key_data)
            kid = key_data.get("kid")
            if kid:
                keys[kid] = key

        self._public_keys = keys
        self._cache_expiry = time.monotonic() + _CACHE_TTL_SECONDS
        return keys

    async def verify_id_token(self, id_token: str) -> GoogleUserData:
        try:
            # Get the key ID from the unverified header
            unverified_header = _decode_jwt_header(id_token)
            kid = unverified_header.get("kid")

            # C-001: Reject tokens without a kid — prevents jwt.decode(key=None)
            if not kid:
                raise TokenInvalidError(
                    "Google ID token is missing 'kid' header — cannot verify signature.",
                    code="auth.token_invalid",
                )

            keys = await self._fetch_public_keys()
            key = keys.get(kid)

            # C-001: On cache miss, force-refresh and retry once before failing.
            if key is None:
                logger.info(
                    "[GoogleOAuth] kid=%s not in cache — forcing key refresh.",
                    kid,
                )
                keys = await self._fetch_public_keys(force=True)
                key = keys.get(kid)

            if key is None:
                raise TokenInvalidError(
                    f"Google ID token kid={kid} not found after key refresh.",
                    code="auth.token_invalid",
                )

            token = jwt.decode(id_token, key)

            # Manually validate issuer claim
            iss = token.claims.get("iss")
            if iss not in ("https://accounts.google.com", "accounts.google.com"):
                raise TokenInvalidError(
                    f"Google ID token has invalid issuer: {iss}",
                    code="auth.token_invalid",
                )

            aud = token.claims.get("aud")
            if aud != self._client_id:
                raise TokenInvalidError(
                    f"Google ID token audience mismatch: {aud}",
                    code="auth.token_invalid",
                )

            return GoogleUserData(
                google_sub=str(token.claims["sub"]),
                email=str(token.claims.get("email", "")),
                email_verified=bool(token.claims.get("email_verified", False)),
                name=str(token.claims.get("name", "")),
                avatar_url=str(token.claims["picture"]) if "picture" in token.claims else None,
            )

        except ExpiredTokenError:
            raise TokenInvalidError(
                "Google ID token has expired.",
                code="auth.token_expired",
            ) from None
        except (BadSignatureError, InvalidClaimError, ValueError) as exc:
            raise TokenInvalidError(
                f"Invalid Google ID token: {exc}",
                code="auth.token_invalid",
            ) from exc
