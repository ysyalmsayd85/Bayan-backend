"""Pure compile-time constants: UI labels and callback prefixes."""

# ============================================================
#  config/constants.py — Zamzam Library Bot
#  Pure compile-time constants: UI labels and callback prefixes.
#
#  Rules enforced by this module:
#    • No imports from application, domain, or interfaces layers.
#    • No mutable state (no caches, no locks, no runtime objects).
#    • Every symbol is a plain str or int literal.
# ============================================================

from __future__ import annotations

# ── Pagination ────────────────────────────────────────────────
BOOKS_PER_PAGE: int = 25

# ── Anti-flood threshold (seconds) ───────────────────────────
#    Owned here as a pure numeric constant; enforcement logic lives
#    in the application layer (services/flood_guard.py).
ANTI_FLOOD_SECONDS: float = 1.5

# ── Reply-keyboard button labels ─────────────────────────────
BACK_BTN: str = "🔙 رجوع للقائمة الرئيسية"
SEARCH_BTN: str = "🔍 بحث"
CANCEL_BTN: str = "❌ إلغاء"
LIBRARY_BTN: str = "📚 المكتبة الكاملة"

# ── Inline-keyboard callback data prefixes ───────────────────
#    Each prefix is kept short to stay well within Telegram's
#    64-byte callback_data limit when combined with an ID suffix.
CB_BOOK: str = "bk"  # book detail view
CB_SEND: str = "sn"  # send/download book file
CB_PAGE: str = "pg"  # pagination
CB_SRCH: str = "sr"  # search result item
CB_CATUP: str = "cu"  # category picker during upload
CB_REQ: str = "request_book"  # book request flow

# ── Admin callback namespace ─────────────────────────────────
CB_ADM_NS: str = "adm"  # all admin callbacks are prefixed adm:<action>
