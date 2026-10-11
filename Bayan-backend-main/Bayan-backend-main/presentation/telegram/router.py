"""presentation/telegram/router.py.

──────────────────────────────────────────────────────────────────────────────
Central Presentation Router — مكتبة زمزم 📚.

This module is the single composition root for ALL Telegram handler routers.
The application bootstrap (``infrastructure/bootstrap.py``) imports only
``main_router`` from here and includes it into the root ``Dispatcher``.

Design
──────
• One ``main_router`` gathers every feature's sub-router via
  ``include_router``.  Order matters for handler priority — more specific
  routers (e.g. admin) should come before catch-all text handlers.
• Each feature lives in its own handler module and owns its ``Router``
  instance.  This keeps the composition root lean and makes adding new
  features a one-liner here.
• No handler logic lives in this file — pure wiring only.

PHASE 3 ADDITION — Channel Listener
───────────────────────────────────
The ``channel_listener_handler`` subscribes to ``channel_post`` events
(NOT regular ``message`` events) — so it operates on a completely
separate update class and CANNOT conflict with any of the other routers
below.  It can be registered anywhere in the list, but it lives at the
end for clarity since channel-post handling is conceptually a
"background" feature.

Adding a new feature
────────────────────
1. Create ``presentation/handlers/<feature>_handler.py``.
2. Define a module-level ``router: Router = Router(name="<feature>")``.
3. Register it here with ``main_router.include_router(<feature>_handler.router)``.
"""

from __future__ import annotations

import logging

from aiogram import Router

from config.rate_limits import get_limit

# ── Production layout: all handlers live under presentation.telegram.handlers ─
from presentation.telegram.handlers import (
    admin_handler,
    admin_queue_handler,  # ← STAGE 3
    admin_upload_handler,  # ← Admin manual upload (FSM)
    admin_users_handler,  # ← STAGE 3
    book_action_handler,
    categories_handler,
    channel_listener_handler,  # ← Phase 3: Autonomous channel indexer
    chat_handler,
    download_handler,
    help_handler,
    search_handler,  # ← FSM-aware book search handler
    start_handler,
)
from presentation.telegram.middleware.throttling import ThrottlingMiddleware

logger = logging.getLogger(__name__)

# ── Main Router ──────────────────────────────────────────────────────────────
main_router: Router = Router(name="zamzam_library")


# ════════════════════════════════════════════════════════════════════════════
# Sub-router registration (ORDER MATTERS — most specific first)
# ════════════════════════════════════════════════════════════════════════════

# 1. Core commands: /start and /help — highest priority
main_router.include_router(start_handler.router)
main_router.include_router(help_handler.router)

# 2. Inline button interactions — typed CallbackData filters ensure these only
#    fire on their specific prefixes, so order among them is not critical.
main_router.include_router(categories_handler.router)
main_router.include_router(download_handler.router)
main_router.include_router(book_action_handler.router)

# 3. Admin commands — placed before the catch-all so admin text commands are
#    intercepted before reaching Zamzam's free-chat handler.
main_router.include_router(admin_handler.router)
main_router.include_router(admin_users_handler.router)  # ← STAGE 3
main_router.include_router(admin_queue_handler.router)  # ← STAGE 3
main_router.include_router(admin_upload_handler.router)

# 4. FSM-scoped search handler — MUST come before the catch-all chat handler.
#    Its filter (F.text + state=SEARCH_QUERY) makes it fire ONLY when the user
#    is in state 10; all other text messages fall through to chat_handler.
main_router.include_router(search_handler.router)

# 5. CATCH-ALL: Chat / free-text handler — MUST be registered LAST among the
#    message-based handlers.  It uses ``F.text`` with no further filters and
#    will consume every plain text message not matched by the routers above.
main_router.include_router(chat_handler.router)

# ── Phase 3: Channel Listener ───────────────────────────────────────────────
# Channel-post events ONLY — uses @router.channel_post(F.document) under
# the hood.  Cannot conflict with any message-based handler above; safe
# to register at the very end.
main_router.include_router(channel_listener_handler.router)
# ────────────────────────────────────────────────────────────────────────────


# ── Apply per-router throttling middleware ────────────────────────────────
for sr in main_router.sub_routers:
    limit = get_limit(sr.name)
    if limit is None:
        logger.debug("[Router] throttling exempt for router=%r", sr.name)
        continue
    sr.message.middleware(ThrottlingMiddleware(limit.max_requests, limit.window_seconds, bucket=sr.name))
    sr.callback_query.middleware(ThrottlingMiddleware(limit.max_requests, limit.window_seconds, bucket=sr.name))
    logger.debug(
        "[Router] throttling applied to router=%r (%d req/%ds)",
        sr.name,
        limit.max_requests,
        limit.window_seconds,
    )

# ────────────────────────────────────────────────────────────────────────────

logger.info(
    "[Router] main_router assembled with %d sub-router(s): %s",
    len(main_router.sub_routers),
    [r.name for r in main_router.sub_routers],
)

__all__ = ["main_router"]
