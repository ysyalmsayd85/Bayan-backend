"""R15: JWT_ALGORITHM is wired to JwtAdapter and pinned on decode.

The signing algorithm must come from the validated ``JWT_ALGORITHM`` setting
(allowlist: HS256/HS384/HS512/RS256) and every verification must pin with
``algorithms=[self._algorithm]`` so a crafted token cannot force "none" or a
different HMAC mode.
"""

from __future__ import annotations

import asyncio
import inspect
from pathlib import Path

import pytest

from config.auth_settings import AuthSettings
from infrastructure.adapters.jwt_adapter import JwtAdapter

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _bootstrap_src() -> str:
    return (_REPO_ROOT / "infrastructure" / "bootstrap_auth.py").read_text(encoding="utf-8")


def test_bootstrap_wires_configured_algorithm() -> None:
    assert "algorithm=auth_settings.JWT_ALGORITHM" in _bootstrap_src()


def test_jwt_adapter_pins_algorithm_on_verify() -> None:
    for method_name in ("verify_access_token", "verify_refresh_token", "verify_challenge_token"):
        src = inspect.getsource(getattr(JwtAdapter, method_name))
        assert "algorithms=[self._algorithm]" in src


def test_auth_settings_rejects_unknown_algorithm() -> None:
    AuthSettings.model_validate(
        {"JWT_SECRET_KEY": "0" * 32, "JWT_ALGORITHM": "HS256"},
    )

    with pytest.raises(ValueError):
        AuthSettings.model_validate(
            {"JWT_SECRET_KEY": "0" * 32, "JWT_ALGORITHM": "none"},
        )
    with pytest.raises(ValueError):
        AuthSettings.model_validate(
            {"JWT_SECRET_KEY": "0" * 32, "JWT_ALGORITHM": "HS256-secret"},
        )


def test_jwt_adapter_roundtrip_uses_configured_algorithm() -> None:
    # A token must be accepted by the same adapter that minted it (same
    # algorithm), proving the wiring end-to-end rather than only in source.
    adapter = JwtAdapter(
        secret_key="0" * 32,
        algorithm="HS256",
        access_token_expire_minutes=15,
    )

    async def _roundtrip() -> None:
        token = await adapter.sign_access_token("u1", "s1")
        claims = await adapter.verify_access_token(token)
        assert str(claims.sub) == "u1"

    asyncio.run(_roundtrip())


def test_jwt_adapter_rejects_token_with_wrong_algorithm() -> None:
    # A token minted with HS384 must be rejected by an HS256-pinned adapter
    # (algorithm confusion / downgrade protection).
    import jwt as pyjwt

    from shared.errors import TokenInvalidError

    token = pyjwt.encode({"sub": "u1", "exp": 2_000_000_000}, "0" * 32, algorithm="HS384")
    adapter = JwtAdapter(secret_key="0" * 32, algorithm="HS256")

    async def _verify() -> None:
        await adapter.verify_access_token(token)

    with pytest.raises(TokenInvalidError):
        asyncio.run(_verify())
