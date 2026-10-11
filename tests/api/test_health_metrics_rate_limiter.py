"""R30 / §5.7: the health/metrics read-path limiter policy.

Health, readiness and metrics endpoints are reachable for probes but bounded
by a dedicated per-IP limiter (``check_health_metrics_rate_limit``).  Under
§2.9/R14 it fails closed in production when Redis is down or absent, and
degrades to the in-memory window in dev.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from redis.exceptions import RedisError

import presentation.api.rate_limiter as rl
from presentation.api.rate_limiter import check_health_metrics_rate_limit


class _BrokenRedis:
    async def script_load(self, _script: str) -> str:
        raise RedisError("redis down")


class _GoodRedis:
    async def script_load(self, _script: str) -> str:
        return "sha"

    async def evalsha(self, *_: object, **__: object) -> int:
        return 1


class _FakeClient:
    host = "192.0.2.2"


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
    monkeypatch.setattr(rl, "_is_production", lambda: prod)


@pytest.fixture(autouse=True)
def _clean_state() -> None:
    rl._per_user_lua_sha = None
    yield
    rl._HEALTH_METRICS_MEM_STORE._buckets.clear()


async def test_prod_allowed_under_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, True)
    await check_health_metrics_rate_limit(_FakeRequest(_GoodRedis()))


async def test_dev_redis_error_falls_back_to_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, False)

    # Redis down in dev — the local memory window still enforces the budget
    # (200/min per IP), so enough probes eventually 429.
    for _ in range(200):
        await check_health_metrics_rate_limit(_FakeRequest(_BrokenRedis()))
    with pytest.raises(HTTPException) as exc:
        await check_health_metrics_rate_limit(_FakeRequest(_BrokenRedis()))
    assert exc.value.status_code == 429


async def test_prod_redis_error_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, True)

    with pytest.raises(HTTPException) as exc:
        await check_health_metrics_rate_limit(_FakeRequest(_BrokenRedis()))
    assert exc.value.status_code == 429


async def test_prod_no_redis_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, True)

    with pytest.raises(HTTPException) as exc:
        await check_health_metrics_rate_limit(_FakeRequest(None))
    assert exc.value.status_code == 429


async def test_dev_no_redis_uses_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_prod(monkeypatch, False)
    await check_health_metrics_rate_limit(_FakeRequest(None))
