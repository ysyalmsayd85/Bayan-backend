"""R14: the admin rate limiter must fail closed in production.

Matches the general ``RateLimiter`` and ``per_user_request_limiter`` F-10
semantics: Redis down (or absent) in production ⇒ the request is rejected with
429 instead of silently degrading to a per-process window (which a multi-worker
deployment could bypass by rotating across workers).
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from redis.exceptions import RedisError

import presentation.api.admin_rate_limiter as arl
from presentation.api.admin_rate_limiter import check_admin_rate_limit


class _BrokenRedis:
    async def script_load(self, _script: str) -> str:
        raise RedisError("redis down")


class _GoodRedis:
    async def script_load(self, _script: str) -> str:
        return "sha"

    async def evalsha(self, *_: object, **__: object) -> int:
        return 1


class _FakeClient:
    host = "192.0.2.1"


class _FakeAppState:
    def __init__(self, redis: object | None) -> None:
        self.redis = redis


class _FakeApp:
    def __init__(self, redis: object | None) -> None:
        self.state = _FakeAppState(redis)


class _FakeRequest:
    def __init__(self, redis: object | None) -> None:
        self.app = _FakeApp(redis)
        self.headers: dict[str, str] = {}
        self.client = _FakeClient()


def _patch_prod(monkeypatch: pytest.MonkeyPatch, prod: bool) -> None:
    monkeypatch.setattr(arl, "_is_production", lambda: prod)


@pytest.fixture(autouse=True)
def _clean_state() -> None:
    arl._admin_lua_sha = None
    yield
    arl._ADMIN_MEM_STORE._buckets.clear()


async def test_prod_now_allowed_under_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, True)
    await check_admin_rate_limit(_FakeRequest(_GoodRedis()), tier="write")


async def test_dev_redis_error_falls_back_to_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, False)

    # Redis down in dev — the local memory window still enforces the limit.
    # "backup" allows only 3 requests per 60 s.
    for _ in range(3):
        await check_admin_rate_limit(_FakeRequest(_BrokenRedis()), tier="backup")
    with pytest.raises(HTTPException) as exc:
        await check_admin_rate_limit(_FakeRequest(_BrokenRedis()), tier="backup")
    assert exc.value.status_code == 429


async def test_prod_redis_error_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, True)

    with pytest.raises(HTTPException) as exc:
        await check_admin_rate_limit(_FakeRequest(_BrokenRedis()), tier="sensitive")
    assert exc.value.status_code == 429


async def test_prod_no_redis_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, True)

    with pytest.raises(HTTPException) as exc:
        await check_admin_rate_limit(_FakeRequest(None), tier="write")
    assert exc.value.status_code == 429


async def test_dev_no_redis_uses_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, False)
    await check_admin_rate_limit(_FakeRequest(None), tier="read")
