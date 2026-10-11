"""Integer state identifiers for every ConversationHandler."""

# ============================================================
#  config/conv_states.py — Zamzam Library Bot
#  Integer state identifiers for every ConversationHandler.
#
#  Rules:
#    • Values are plain int constants — no logic, no imports.
#    • Each conversation block owns a non-overlapping numeric range
#      so accidental cross-handler state collisions are impossible.
#    • Dead / legacy states (STATE_PROMOTE_REVIEW, STATE_SUB_PIN_SETUP,
#      etc.) are intentionally omitted — see Phase 3 clean-up notes.
# ============================================================

from __future__ import annotations

# ── Upload conversation  (range 0–9) ─────────────────────────
#    Entry: user sends a PDF document.
UPLOAD_TITLE: int = 0  # waiting for the book title text
UPLOAD_AUTHOR: int = 1  # waiting for the author name text
UPLOAD_DESC: int = 2  # waiting for the description text
UPLOAD_CATEGORY: int = 3  # waiting for inline category selection

# ── Search conversation  (range 10–19) ───────────────────────
#    Entry: user taps SEARCH_BTN or types a natural-language query.
SEARCH_QUERY: int = 10  # waiting for the book title query
SEARCH_AUTHOR: int = 11  # waiting for author refinement or skip

# ── Admin conversation  (range 20–39) ────────────────────────
#    Entry: privileged command / callback routed through admin gate.
ADMIN_MAIN: int = 20  # top-level admin menu
ADMIN_BROADCAST: int = 21  # composing a broadcast message
ADMIN_BAN_USER: int = 22  # entering a user-id to ban
ADMIN_UNBAN_USER: int = 23  # entering a user-id to unban
ADMIN_DELETE_BOOK: int = 24  # entering a book-id to delete
ADMIN_EDIT_BOOK: int = 25  # selecting which book field to edit
ADMIN_EDIT_FIELD: int = 26  # receiving the new field value
