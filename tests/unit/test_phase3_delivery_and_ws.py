"""Phase 3 (P3-2..P3-16) regression checks.

Two layers:
1. DB/Redis-free source-inspection checks (same approach as
   ``tests/unit/test_phase2_tenant_and_update_fixes.py``) locking in the
   delivery/consumer, bot-handler and throttling fixes.
2. A pure-asyncio behavioural test for the WebSocket ``ConnectionManager``
   (no DB, no Redis needed).
"""

from __future__ import annotations

import inspect
import textwrap

import pytest


def _source(obj: object) -> str:
    return textwrap.dedent(inspect.getsource(obj))


# ─────────────────────────────────────────────────────────────────────────────
# Delivery / consumer reliability (P3-9..P3-15)
# ─────────────────────────────────────────────────────────────────────────────


class TestStreamConsumerReliability:
    def test_catches_rate_limited_error(self) -> None:
        # C-1: a Telegram 429 must no longer escape the run loop.
        from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer

        src = _source(RedisStreamDeliveryConsumer._consume_streams)
        assert "except RateLimitedError" in src

    def test_reclaims_pel_via_xautoclaim(self) -> None:
        # H-3: crashed-owned messages in the PEL are reclaimed, not lost.
        from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer

        src = _source(RedisStreamDeliveryConsumer._reclaim_pending)
        assert "xautoclaim" in src

    def test_run_guards_database_errors(self) -> None:
        # H-4: Postgres hiccups must not crash the bot consumer.
        from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer

        src = _source(RedisStreamDeliveryConsumer.run)
        assert "SQLAlchemyError" in src

    def test_fallback_uses_real_redis_error(self) -> None:
        # H-1: the Redis->Postgres fallback must match redis.exceptions.RedisError,
        # not the builtin ConnectionError (which never fires).
        from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer

        src = _source(RedisStreamDeliveryConsumer._consume_streams)
        assert "except RedisError" in src
        assert "except ConnectionError" not in src

    def test_success_marks_outbox_delivered(self) -> None:
        # H-2: stream delivery marks the outbox row delivered so the poller
        # won't re-send (no double delivery).
        from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer

        src = _source(RedisStreamDeliveryConsumer._process_message)
        assert "_mark_delivered_in_postgres" in src

    def test_attempts_parse_is_defensive(self) -> None:
        # M-7: a non-numeric attempts field must not crash the consumer.
        from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer

        src = _source(RedisStreamDeliveryConsumer._process_message)
        assert "except (TypeError, ValueError)" in src


class TestOutboxConsumerReliability:
    def test_run_guards_database_errors(self) -> None:
        # H-4: outbox consumer must survive Postgres errors.
        from infrastructure.consumers.outbox_delivery_consumer import OutboxDeliveryConsumer

        src = _source(OutboxDeliveryConsumer.run)
        assert "SQLAlchemyError" in src

    def test_claim_orders_by_attempts(self) -> None:
        # M-1: head-of-line starvation avoided by de-prioritising retried rows.
        from infrastructure.consumers.outbox_delivery_consumer import (
            _CLAIM_ONE_SQL,
        )

        assert "ORDER BY attempts ASC" in str(_CLAIM_ONE_SQL)

    def test_rate_limit_bumps_attempts_before_raising(self) -> None:
        # M-1: a rate-limited row is marked (attempts++) so it falls behind.
        from infrastructure.consumers.outbox_delivery_consumer import OutboxDeliveryConsumer

        src = _source(OutboxDeliveryConsumer._process_row_inner)
        assert "_MARK_RETRY_SQL" in src
        assert "raise RateLimitedError" in src


class TestWorkerFaultIsolation:
    def test_safe_process_traps_item_exceptions(self) -> None:
        # H-5: one raising item must not strand the whole batch.
        from entrypoints.worker_main import _run_worker_loop

        src = _source(_run_worker_loop)
        assert "async def _safe_process" in src
        assert "except asyncio.CancelledError:" in src
        assert "increment_retries" in src


class TestDispatcherIntContract:
    def test_postgres_write_is_uuid_safe(self) -> None:
        # M-3: non-numeric ids must not crash dispatch().
        from infrastructure.adapters.redis_stream_dispatcher import (
            RedisStreamNotificationDispatcher,
        )

        src = _source(RedisStreamNotificationDispatcher._write_to_postgres)
        assert "_safe_int" in src

    def test_sentinel_dead_code_removed(self) -> None:
        import config.settings

        settings_src = inspect.getsource(config.settings)
        assert "REDIS_SENTINEL_URL" not in settings_src


# ─────────────────────────────────────────────────────────────────────────────
# Bot handler fixes (P3-2..P3-8)
# ─────────────────────────────────────────────────────────────────────────────


class TestAdminUploadHandler:
    def test_no_super_admin_env_backdoor(self) -> None:
        # P3-2: the SUPER_ADMIN_ID env backdoor is gone.
        import presentation.telegram.handlers.admin_upload_handler as m

        src = inspect.getsource(m)
        assert "SUPER_ADMIN_ID" not in src
        assert "AdminRepo" in src

    def test_fsm_steps_recheck_admin(self) -> None:
        # P3-2 D7: admin privileges are re-verified during FSM continuation.
        import presentation.telegram.handlers.admin_upload_handler as m

        for step in (
            "process_title",
            "process_author",
            "process_description",
            "process_year",
            "process_subcategory",
        ):
            fn = getattr(m, step)
            src = _source(fn)
            assert "await _is_admin(" in src

    def test_upload_uses_real_extension(self) -> None:
        # P3-6: R2 filename uses the detected file extension, not .pdf.
        import presentation.telegram.handlers.admin_upload_handler as m

        src = _source(m.process_subcategory)
        assert '"file_ext"' in src
        assert "file_name = f\"{data['book_title']}.{ext}\"" in src


class TestBotHandlerFixes:
    def test_audit_stats_uses_timestamp(self) -> None:
        # P3-3: admin audit stats read AuditEvent.timestamp (not [??]).
        from presentation.telegram.handlers.admin_handler import _format_stats

        src = _source(_format_stats)
        assert '"timestamp"' in src

    def test_help_removed_from_generic_navigation(self) -> None:
        # P3-5: 'help' destination is removed so the dedicated help_handler
        # (full guide) fires instead of the truncated generic branch.
        from presentation.telegram.handlers.start_handler import handle_navigation

        src = _source(handle_navigation)
        assert '"help"' not in src
        assert 'dest == "main_menu"' in src

    def test_assert_profile_replaced(self) -> None:
        # P3-7: the `assert profile is not None` crash path is gone.
        from presentation.telegram.handlers.start_handler import _upsert_user_data

        src = _source(_upsert_user_data)
        assert "assert old_user.profile is not None" not in src
        assert "if old_user.profile is None:" in src

    def test_dead_handle_download_removed(self) -> None:
        # P3-7: dead _handle_download in book_action_handler is removed.
        import presentation.telegram.handlers.book_action_handler as m

        src = inspect.getsource(m)
        assert "_handle_download" not in src


class TestThrottlingMiddleware:
    def test_key_is_namespaced_by_bucket(self) -> None:
        # M-2: per-router isolation via the bucket segment in the key.
        from presentation.telegram.middleware.throttling import ThrottlingMiddleware

        src = _source(ThrottlingMiddleware.__call__)
        assert "_REDIS_PREFIX}{self._bucket}" in src

    def test_fallback_catches_real_redis_error(self) -> None:
        # P3-8: the dead fallback now matches redis.exceptions.RedisError.
        from presentation.telegram.middleware.throttling import ThrottlingMiddleware

        src = _source(ThrottlingMiddleware._redis_is_allowed)
        assert "except RedisError" in src
        assert "except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError)" not in src


# ─────────────────────────────────────────────────────────────────────────────
# WebSocket ConnectionManager (P3-16 / M-4)
# ─────────────────────────────────────────────────────────────────────────────


class _FakeWebSocket:
    def __init__(self, fail_send: bool = False) -> None:
        self.fail_send = fail_send
        self.sent: list[str] = []
        self.accepted = False
        self.closed: list[tuple[int, str]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_text(self, payload: str) -> None:
        if self.fail_send:
            raise RuntimeError("socket closed")
        self.sent.append(payload)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append((code, reason))


class TestConnectionManager:
    @pytest.mark.asyncio
    async def test_send_personal_delivers_to_all_connections(self) -> None:
        from presentation.api.websocket import ConnectionManager

        mgr = ConnectionManager()
        a = _FakeWebSocket()
        b = _FakeWebSocket()
        await mgr.connect(a, "u1")
        await mgr.connect(b, "u1")
        await mgr.send_personal("u1", {"x": 1})
        assert a.accepted and b.accepted
        assert len(a.sent) == 1 and len(b.sent) == 1
        assert mgr.active_count == 2

    @pytest.mark.asyncio
    async def test_disconnect_is_idempotent(self) -> None:
        from presentation.api.websocket import ConnectionManager

        mgr = ConnectionManager()
        a = _FakeWebSocket()
        await mgr.connect(a, "u1")
        await mgr.disconnect(a, "u1")
        await mgr.disconnect(a, "u1")  # must not raise
        assert mgr.active_count == 0
        assert mgr.is_connected("u1") is False

    @pytest.mark.asyncio
    async def test_per_user_cap_evicts_oldest(self) -> None:
        from presentation.api.websocket import ConnectionManager

        mgr = ConnectionManager()
        sockets = [_FakeWebSocket() for _ in range(6)]
        for ws in sockets:
            await mgr.connect(ws, "u1")
        assert mgr.active_count == 5
        assert sockets[0].closed  # oldest evicted
        assert all(not s.closed for s in sockets[1:])

    @pytest.mark.asyncio
    async def test_dead_connection_removed_on_send_error(self) -> None:
        from presentation.api.websocket import ConnectionManager

        mgr = ConnectionManager()
        good = _FakeWebSocket()
        bad = _FakeWebSocket(fail_send=True)
        await mgr.connect(good, "u1")
        await mgr.connect(bad, "u1")
        await mgr.send_personal("u1", {"x": 1})
        assert mgr.active_count == 1
        assert len(good.sent) == 1


class TestWebSocketAuthReCheck:
    """P3-16: per-connection auth re-check must close on token expiry."""

    @pytest.mark.asyncio
    async def test_token_is_expired_on_expiry_error(self) -> None:
        from presentation.api.routers.websocket_router import _token_is_expired
        from shared.errors import TokenExpiredError

        class _FakeJwt:
            async def verify_access_token(self, token: str) -> object:
                raise TokenExpiredError("expired")

        assert await _token_is_expired(_FakeJwt(), "tok") is True

    @pytest.mark.asyncio
    async def test_token_is_expired_false_on_valid(self) -> None:
        from presentation.api.routers.websocket_router import _token_is_expired

        class _FakeJwt:
            async def verify_access_token(self, token: str) -> object:
                return object()

        assert await _token_is_expired(_FakeJwt(), "tok") is False

    @pytest.mark.asyncio
    async def test_token_is_expired_ignores_transient_errors(self) -> None:
        # A transient provider error must not disconnect a live session.
        from presentation.api.routers.websocket_router import _token_is_expired

        class _FakeJwt:
            async def verify_access_token(self, token: str) -> object:
                raise RuntimeError("network hiccup")

        assert await _token_is_expired(_FakeJwt(), "tok") is False

    def test_endpoint_has_periodic_auth_recheck(self) -> None:
        # The endpoint must re-verify the token periodically and close on expiry.
        from presentation.api.routers.websocket_router import websocket_endpoint

        src = _source(websocket_endpoint)
        assert "_AUTH_REFRESH_SECONDS" in src
        assert "_token_is_expired" in src
        assert 'reason="Token has expired"' in src

    def test_endpoint_gates_on_token_present_and_user_match(self) -> None:
        from presentation.api.routers.websocket_router import websocket_endpoint

        src = _source(websocket_endpoint)
        assert 'query_params.get("token")' in src
        assert "TokenInvalidError" in src
        assert "TokenExpiredError" in src
        assert "User ID mismatch" in src


class TestR11WsAuthHardening:
    """R11 (FIX PLAN §2.6): first-frame auth, Origin allowlist, connect budgets."""

    def test_endpoint_requires_first_frame_auth(self) -> None:
        import importlib

        from presentation.api.routers.websocket_router import websocket_endpoint

        mod = importlib.import_module("presentation.api.routers.websocket_router")
        mod_src = inspect.getsource(mod)
        # First-frame auth constants live at module scope (used by the router).
        assert "_AUTH_FRAME_TYPE" in mod_src
        assert "_AUTH_FRAME_TIMEOUT_SECONDS" in mod_src
        # The endpoint wires the origin gate and both connect budgets.
        src = _source(websocket_endpoint)
        assert "_origin_is_allowed" in src
        assert "ws_connect_allowed_by_ip" in src
        assert "ws_connect_allowed_by_user" in src
        assert "_read_auth_token" in src
        assert 'reason="Authentication required"' in src

    def test_url_token_is_rejected_not_accepted(self) -> None:
        # The old `?token=` handshake (which leaked the access token into
        # proxy/access logs) must now be refused with a close, never honoured.
        from presentation.api.routers.websocket_router import websocket_endpoint

        src = _source(websocket_endpoint)
        assert 'websocket.query_params.get("token")' in src
        assert 'reason="Token in URL is not supported"' in src

    def test_origin_check_is_default_deny(self) -> None:
        from presentation.api.routers.websocket_router import _origin_is_allowed

        # No Origin header ⇒ cross-origin ⇒ reject (default-deny), unless the
        # allowlist contains "*" (explicit dev-only escape hatch).
        src = _source(_origin_is_allowed)
        assert "return False" in src
        assert 'headers.get("origin")' in src
        assert "cors_origins" in src

    def test_rate_limiter_exposes_ws_connect_budgets(self) -> None:
        import presentation.api.rate_limiter as rl

        src = inspect.getsource(rl)
        assert "ws_connect_allowed_by_ip" in src
        assert "ws_connect_allowed_by_user" in src
        assert 'reason="Too many connections"' not in src  # close codes live in the router

    async def test_rate_limiter_ws_budget_fails_closed_on_prod_redis_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # F-10 semantics reused: Redis down in production ⇒ new handshakes are
        # refused (not silently granted a per-process window).
        from redis.exceptions import RedisError

        import presentation.api.rate_limiter as rl

        monkeypatch.setattr(rl, "_is_production", lambda: True)

        class _BrokenRedis:
            async def script_load(self, _script: str) -> str:
                raise RedisError("redis down")

        assert await rl._ws_connect_allowed(_BrokenRedis(), "user:u1", 5) is False

        monkeypatch.setattr(rl, "_is_production", lambda: False)
        rl._WS_MEM_STORE._buckets.clear()
        assert await rl._ws_connect_allowed(_BrokenRedis(), "user:u1", 5) is True


# ─────────────────────────────────────────────────────────────────────────────
# P3-10 / P3-11 / P3-13 fixes
# ─────────────────────────────────────────────────────────────────────────────


class TestDeliveryModeConfig:
    def test_settings_have_delivery_mode(self) -> None:
        # P3-10: DELIVERY_MODE selects a single writer.
        import config.settings

        src = inspect.getsource(config.settings)
        assert "DELIVERY_MODE" in src
        assert '"stream"' in src and '"outbox"' in src and '"dual"' in src

    def test_bot_main_respects_delivery_mode(self) -> None:
        # P3-10: the bot starts the selected consumer(s) only.
        import entrypoints.bot_main

        src = inspect.getsource(entrypoints.bot_main.main)
        assert "DELIVERY_MODE" in src
        assert "delivery_mode" in src

    def test_stream_consumer_name_is_per_worker(self) -> None:
        # P3-11: unique consumer name per worker prevents starvation.
        import infrastructure.consumers.redis_stream_consumer as m

        src = inspect.getsource(m)
        assert "socket.gethostname()" in src
        assert "os.getpid()" in src
        assert "REDIS_STREAM_CONSUMER" in src

    def test_stream_consumer_processes_all_batch_messages(self) -> None:
        # P3-13: every XREADGROUP message is processed, not just messages[0].
        import infrastructure.consumers.redis_stream_consumer as m

        src = _source(m.RedisStreamDeliveryConsumer._consume_streams)
        # The processing loop must iterate over the whole batch returned per
        # stream, not short-circuit on the first message only.
        assert "for msg_id, data in messages:" in src

    def test_postgres_fallback_marks_delivered(self) -> None:
        # P3-15: the stream-consumer Postgres fallback marks the row delivered
        # to avoid duplicate delivery after Redis recovers.
        import infrastructure.consumers.redis_stream_consumer as m

        src = _source(m.RedisStreamDeliveryConsumer._deliver_from_postgres)
        assert "status = 'delivered'" in src
        assert "_MARK_FAILED_SQL" in src
