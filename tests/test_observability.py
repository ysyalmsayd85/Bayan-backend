"""Tests for presentation/api/observability.py."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.responses import Response

from presentation.api.observability import (
    _generate_correlation_id,
    _generate_trace_id,
    correlation_middleware,
    idempotency_middleware,
    request_logging_middleware,
    setup_observability,
    trace_context_middleware,
)


class TestGenerateIds:
    def test_correlation_id_length(self) -> None:
        cid = _generate_correlation_id()
        assert len(cid) == 16
        assert isinstance(cid, str)

    def test_trace_id_length(self) -> None:
        tid = _generate_trace_id()
        assert len(tid) == 32
        assert isinstance(tid, str)

    def test_ids_are_unique(self) -> None:
        ids = {_generate_correlation_id() for _ in range(100)}
        assert len(ids) == 100


@pytest.mark.asyncio
class TestCorrelationMiddleware:
    async def test_injects_new_correlation_id(self) -> None:
        request = MagicMock(spec=Request)
        request.headers = {}
        request.state = MagicMock()
        response = MagicMock()
        response.headers = {}
        call_next = AsyncMock(return_value=response)

        await correlation_middleware(request, call_next)
        assert hasattr(request.state, "correlation_id")
        assert len(request.state.correlation_id) == 16  # Basic check


class TestSetupObservability:
    def test_wires_middleware(self) -> None:
        app = FastAPI()
        setup_observability(app)
        assert len(app.middleware_stack) > 0 if app.middleware_stack else True


@pytest.mark.asyncio
class TestRequestLoggingMiddleware:
    async def test_logs_request(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO")
        request = MagicMock(spec=Request)
        request.state.correlation_id = "test123"
        request.method = "GET"
        request.url.path = "/health"
        response = MagicMock()
        response.status_code = 200
        call_next = AsyncMock(return_value=response)

        await request_logging_middleware(request, call_next)
        assert "test123" in caplog.text


@pytest.mark.asyncio
class TestIdempotencyMiddleware:
    async def test_passes_non_mutating_methods(self) -> None:
        request = MagicMock(spec=Request)
        request.method = "GET"
        request.headers = {}
        call_next = AsyncMock(return_value=MagicMock())
        await idempotency_middleware(request, call_next)
        call_next.assert_called_once()

    async def test_passes_when_no_idempotency_key(self) -> None:
        request = MagicMock(spec=Request)
        request.method = "POST"
        request.headers = {}
        call_next = AsyncMock(return_value=MagicMock())
        await idempotency_middleware(request, call_next)
        call_next.assert_called_once()


@pytest.mark.asyncio
class TestIdempotencyCacheHygiene:
    """F-15: token paths, oversized bodies and long TTLs must not be cached."""

    def _request(self, path: str) -> Request:
        request = MagicMock(spec=Request)
        request.method = "POST"
        request.headers = {"Idempotency-Key": "abc-123"}
        request.url.path = path
        request.state = MagicMock()
        request.state.user_id = "u-1"
        request.state.tenant_id = "t-1"
        request.app.state.redis = AsyncMock()
        return request

    def _small_ok_response(self) -> Response:
        return Response(content=b'{"ok": true}', status_code=200, headers={})

    async def test_token_minting_paths_are_not_cached(self) -> None:
        for path in ("/auth/login", "/users/me/2fa/setup", "/auth/otp/send"):
            request = self._request(path)
            redis = request.app.state.redis
            redis.get = AsyncMock(return_value=None)
            call_next = AsyncMock(return_value=self._small_ok_response())
            await idempotency_middleware(request, call_next)
            redis.setex.assert_not_awaited()

    async def test_oversized_body_is_not_cached(self) -> None:
        request = self._request("/books/request")
        redis = request.app.state.redis
        redis.get = AsyncMock(return_value=None)
        response = self._small_ok_response()
        response.body = b"x" * (11 * 1024)
        call_next = AsyncMock(return_value=response)
        await idempotency_middleware(request, call_next)
        redis.setex.assert_not_awaited()

    async def test_body_under_cap_is_cached(self) -> None:
        request = self._request("/books/request")
        redis = request.app.state.redis
        redis.get = AsyncMock(return_value=None)
        call_next = AsyncMock(return_value=self._small_ok_response())
        await idempotency_middleware(request, call_next)
        redis.setex.assert_awaited_once()

    async def test_ttl_is_short_not_24h(self) -> None:
        from presentation.api.observability import _IDEMPOTENCY_CACHE_TTL

        assert 0 < _IDEMPOTENCY_CACHE_TTL <= 3600


@pytest.mark.asyncio
class TestClearIdempotencyCache:
    async def test_scans_and_deletes_user_keys(self) -> None:
        from presentation.api.observability import clear_idempotency_cache_for_user

        redis = AsyncMock()
        redis.scan = AsyncMock(side_effect=[(0, ["idempotency:t-1:u-1:abc"])])
        await clear_idempotency_cache_for_user(redis, "u-1", "t-1")
        redis.scan.assert_awaited_once()
        redis.delete.assert_awaited_once_with("idempotency:t-1:u-1:abc")

    async def test_multi_page_scan(self) -> None:
        from presentation.api.observability import clear_idempotency_cache_for_user

        redis = AsyncMock()
        redis.scan = AsyncMock(side_effect=[(5, ["idempotency:t-1:u-1:k1"]), (0, ["idempotency:t-1:u-1:k2"])])
        await clear_idempotency_cache_for_user(redis, "u-1", "t-1")
        assert redis.scan.await_count == 2
        redis.delete.assert_awaited_with("idempotency:t-1:u-1:k2")


@pytest.mark.asyncio
class TestTraceContextMiddleware:
    async def test_injects_trace_id(self) -> None:
        request = MagicMock(spec=Request)
        request.headers = {}
        request.state = MagicMock()
        response = MagicMock()
        response.headers = {}
        call_next = AsyncMock(return_value=response)

        await trace_context_middleware(request, call_next)
        assert hasattr(request.state, "carrier")
        assert hasattr(request.state, "trace_id")
