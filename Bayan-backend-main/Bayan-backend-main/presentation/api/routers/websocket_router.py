"""presentation/api/routers/websocket_router.py — WebSocket endpoint.

Provides a real-time notification channel for authenticated users.

R11 (FIX PLAN §2.6) — handshake hardening:
- The access token is NO LONGER accepted in the query string (that leaks it
  into proxy/access logs). The first client frame MUST be
  ``{"type": "auth", "token": ...}``; anything else (or a 30 s silence) is
  rejected before the socket is registered. ``?token=`` is rejected outright.
- An ``Origin`` allowlist (the same list as CORS) is checked before the
  handshake is accepted, so a cross-origin socket setup dies before it can
  attempt authentication.
- Per-IP and per-user WebSocket *handshake* budgets are enforced
  (``rate_limiter.ws_connect_allowed_by_{ip,user}``); the per-user open-socket
  cap already lived in ``ConnectionManager``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from application.ports.external.jwt_port import JwtPort
from config.settings import get_settings
from presentation.api.rate_limiter import ws_connect_allowed_by_ip, ws_connect_allowed_by_user
from presentation.api.websocket import manager
from shared.errors import TokenExpiredError, TokenInvalidError

logger = logging.getLogger("bayan.api.websocket")

router = APIRouter(tags=["websocket"])

_AUTH_REFRESH_SECONDS = 60.0
_MAX_MESSAGE_BYTES = 16 * 1024
# R11: a client has this long after the handshake to present its auth frame.
_AUTH_FRAME_TIMEOUT_SECONDS = 30.0
_AUTH_FRAME_TYPE = "auth"


async def _receive_loop(websocket: WebSocket) -> None:
    """Receive/echo loop with an inbound-message size bound."""
    while True:
        raw = await websocket.receive_text()
        if raw and len(raw.encode("utf-8")) > _MAX_MESSAGE_BYTES:
            logger.warning("[WS] Oversized message dropped for user %s", websocket.path_params.get("user_id"))
            continue
        if raw == "ping":
            await websocket.send_text("pong")


async def _token_is_expired(jwt_port: JwtPort, token: str) -> bool:
    """Return True if the token is no longer valid; transient errors are not treated as expiry."""
    try:
        await jwt_port.verify_access_token(token)
        return False
    except (TokenExpiredError, TokenInvalidError):
        return True
    except Exception:  # transient provider error — keep the connection alive
        return False


def _origin_is_allowed(websocket: WebSocket) -> bool:
    """Return True when the handshake ``Origin`` is on the CORS allowlist (R11).

    Browsers always send ``Origin`` for WebSocket upgrades; its absence means
    a non-browser client and is treated as cross-origin/default-deny, exactly
    like the CSRF/SSE posture.
    """
    origin = websocket.headers.get("origin")
    if not origin:
        return False
    try:
        allowed = get_settings().cors_origins
    except Exception:
        allowed = []
    return origin == "*" or origin in allowed


async def _read_auth_token(websocket: WebSocket) -> str | None:
    """Consume the first client frame and return the presented token (R11).

    Returns ``None`` when the frame is missing, malformed, or not an ``auth``
    frame; the caller closes with an auth error. A 30 s grace bounds the wait
    so idle sockets cannot sit in the pre-auth state forever.
    """
    try:
        raw = await asyncio.wait_for(
            websocket.receive_text(),
            timeout=_AUTH_FRAME_TIMEOUT_SECONDS,
        )
    except Exception:
        return None
    try:
        message = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(message, dict) or message.get("type") != _AUTH_FRAME_TYPE:
        return None
    token = message.get("token")
    # Only accept a scalar token — never a nested object or an empty value.
    if not isinstance(token, str) or not token:
        return None
    return token


async def _close(websocket: WebSocket, code: int, reason: str) -> None:
    with contextlib.suppress(Exception):
        await websocket.close(code=code, reason=reason)


@router.websocket("/ws/{user_id}")
async def websocket_endpoint(websocket: WebSocket, user_id: str) -> None:
    """WebSocket endpoint for real-time user notifications.

    Connect with: ws://host/api/v1/ws/{user_id}  — then send
    ``{"type": "auth", "token": <accessToken>}`` as the FIRST frame within
    30 seconds (R11). ``?token=`` in the URL is rejected.
    """
    # R11: the URL must never carry the token (proxy/access-log leakage).
    if websocket.query_params.get("token"):
        await _close(websocket, code=1008, reason="Token in URL is not supported")
        return

    # R11: cross-origin socket setups are rejected before any auth work.
    if not _origin_is_allowed(websocket):
        await _close(websocket, code=1008, reason="Origin not allowed")
        return

    container = getattr(websocket.app.state, "deps", None)
    if container is None:
        await _close(websocket, code=1011, reason="Service unavailable")
        return

    try:
        jwt_port = container.resolve(JwtPort)
    except (KeyError, AttributeError):
        await _close(websocket, code=1011, reason="Authentication service unavailable")
        return

    redis = getattr(websocket.app.state, "redis", None)

    # R11: per-IP handshake budget before we even accept the socket.
    client_ip = websocket.client.host if websocket.client else "unknown"
    if not await ws_connect_allowed_by_ip(redis, client_ip):
        logger.warning("[WS] Connect rate limit hit for IP %s", client_ip)
        await _close(websocket, code=1013, reason="Too many connections")
        return

    await websocket.accept()

    # R11: the first frame must authenticate the socket (30 s grace).
    token = await _read_auth_token(websocket)
    if not token:
        await _close(websocket, code=1008, reason="Authentication required")
        return

    try:
        claims = await jwt_port.verify_access_token(token)
    except TokenExpiredError:
        await _close(websocket, code=1008, reason="Token has expired")
        return
    except TokenInvalidError:
        await _close(websocket, code=1008, reason="Invalid token")
        return

    if str(claims.sub) != user_id:
        await _close(websocket, code=1008, reason="User ID mismatch")
        return

    # R11: per-user handshake budget after the user is known.
    if not await ws_connect_allowed_by_user(redis, user_id):
        logger.warning("[WS] Connect rate limit hit for user %s", user_id)
        await _close(websocket, code=1013, reason="Too many connections")
        return

    await manager.connect(websocket, user_id, accepted=True)
    receive_task = asyncio.create_task(_receive_loop(websocket))
    try:
        while True:
            try:
                # Wait for inbound messages, but re-verify the token periodically
                # so an expired session is closed promptly (P3-16 auth re-check).
                await asyncio.wait_for(asyncio.shield(receive_task), timeout=_AUTH_REFRESH_SECONDS)
                break
            except TimeoutError:
                if await _token_is_expired(jwt_port, token):
                    logger.info("[WS] Token expired/closing for user %s", user_id)
                    await websocket.close(code=1008, reason="Token has expired")
                    break
    except WebSocketDisconnect:
        logger.info("[WS] User %s disconnected.", user_id)
    except Exception as exc:
        logger.warning("[WS] Error for user %s: %s", user_id, exc)
    finally:
        receive_task.cancel()
        # The reconnect loop may have already absorbed the client close and
        # finished the task with a WebSocketDisconnect; never re-raise it here
        # (or mask the shutdown path's own CancelledError).
        try:
            await receive_task
        except asyncio.CancelledError:
            pass
        except WebSocketDisconnect:
            pass
        await manager.disconnect(websocket, user_id)
