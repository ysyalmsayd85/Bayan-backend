"""Regression tests for Phase 1 rate-limiter hardening.

Covers F-09 (X-Forwarded-For spoofing) and F-10 (fail-closed on Redis loss,
crypto-random dedup members).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import Request

from presentation.api import auth_rate_limiter as arl
from presentation.api import rate_limiter as rl

_B64_IP_REPLACEMENT_PREFIX = "ratelimit:"


def _request_with(host: str = "203.0.113.9", xff: str | None = None) -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/books",
        "raw_path": b"/books",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"x-forwarded-for", xff.encode()) if xff else (b"host", b"testserver"),
        ],
        "client": (host, 12345),
        "server": ("testserver", 80),
        "state": {},
    }
    return Request(scope)


class TestNoTrustedProxyIgnoresXff:
    """F-09: with TRUSTED_PROXY_COUNT == 0 the header is never trusted."""

    def test_spoofed_xff_is_ignored_by_client_key(self) -> None:
        limiter = rl.RateLimiter()
        limiter._trusted_proxy_count = 0
        request = _request_with(host="203.0.113.9", xff="10.0.0.1, 127.0.0.1")
        key = limiter._client_key(request)
        assert key == f"{rl._REDIS_PREFIX}203.0.113.9"
        assert "10.0.0.1" not in key
        assert "127.0.0.1" not in key

    def test_spoofed_xff_is_ignored_by_auth_client_ip(self, monkeypatch) -> None:
        monkeypatch.setattr(arl, "get_settings", lambda: SimpleNamespace(TRUSTED_PROXY_COUNT=0))
        request = _request_with(host="203.0.113.9", xff="5.5.5.5, 6.6.6.6")
        ip = arl._client_ip(request)
        assert ip == "203.0.113.9"
        assert "5.5.5.5" not in ip


class TestTrustedProxyUsesRightIndex:
    """F-09: with a trusted proxy, the rightmost N entries are trusted."""

    def test_client_key_picks_first_untrusted_hop(self) -> None:
        limiter = rl.RateLimiter()
        limiter._trusted_proxy_count = 1
        # chain: attacker → our-proxy → real client
        request = _request_with(host="198.51.100.7", xff="203.0.113.9, 198.51.100.7")
        key = limiter._client_key(request)
        assert key == f"{rl._REDIS_PREFIX}203.0.113.9"

    def test_auth_client_ip_picks_first_untrusted_hop(self, monkeypatch) -> None:
        monkeypatch.setattr(arl, "get_settings", lambda: SimpleNamespace(TRUSTED_PROXY_COUNT=1))
        request = _request_with(host="198.51.100.7", xff="203.0.113.9, 198.51.100.7")
        assert arl._client_ip(request) == "203.0.113.9"


class TestMemberGeneration:
    """F-10 (dedup): members must be crypto-random, not random.random()."""

    @pytest.mark.asyncio
    async def test_redis_member_uses_secrets(self, monkeypatch) -> None:
        called_with: dict = {}

        async def fake_evalsha(*args, **kwargs):
            # evalsha(sha, 1, key, max, window, now, member)
            called_with["member"] = args[6]
            return 1

        redis = SimpleNamespace()

        async def fake_script_load(*args):
            return "sha_fake"

        redis.script_load = fake_script_load
        redis.evalsha = fake_evalsha

        monkeypatch.setattr(rl.secrets, "token_hex", lambda n: "a" * (2 * n))

        limiter = rl.RateLimiter()
        limiter._trusted_proxy_count = 0
        allowed = await limiter._redis_is_allowed(redis, "ratelimit:k")
        assert allowed is True
        member = called_with["member"]
        assert "a" * 16 in member
        assert ":" in member


class TestFailClosedSemantics:
    """F-10: production rejects on Redis loss instead of silently degrading."""

    @pytest.mark.asyncio
    async def test_redis_down_fails_closed_in_production(self, monkeypatch) -> None:
        redis = SimpleNamespace()
        redis.script_load = lambda *_: (_ for _ in ()).throw(ConnectionError("down"))
        limiter = rl.RateLimiter()
        limiter._fail_closed = True
        assert await limiter._redis_is_allowed(redis, "ratelimit:k") is False

    @pytest.mark.asyncio
    async def test_redis_down_falls_back_outside_production(self, monkeypatch) -> None:
        redis = SimpleNamespace()
        redis.script_load = lambda *_: (_ for _ in ()).throw(ConnectionError("down"))
        limiter = rl.RateLimiter()
        limiter._fail_closed = False
        limiter.max_requests = 5
        limiter.window_seconds = 60
        assert await limiter._redis_is_allowed(redis, "ratelimit:k") is True

    @pytest.mark.asyncio
    async def test_not_configured_fails_closed_in_production(self, monkeypatch) -> None:
        from unittest.mock import MagicMock

        limiter = rl.RateLimiter()
        limiter._fail_closed = True
        request = MagicMock()
        request.headers.get.return_value = ""
        request.client.host = "203.0.113.9"
        request.app.state.redis = None
        response = await limiter(request, MagicMock(return_value=SimpleNamespace(status_code=200)))
        assert response.status_code == 429
