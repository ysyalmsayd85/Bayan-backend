"""Primary-key strategy registry — F-13 (pragmatic path).

BAYAN_BACKEND_FIX_PLAN — F-13 "Three competing PK strategies"
────────────────────────────────────────────────────────────

The codebase historically mixes three PK schemes:

  * **UUID-36 strings** (``CHAR(36)``/no implicit cast) — the SAAS-era
    strategy used for every *tenant-scoped* entity:
    ``tenants``, ``user_accounts``, ``user_sessions``,
    ``conversations``, ``chat_messages``, ``notifications``, reviews,
    book requests, ingestion jobs, and so on.
  * **Integer SERIAL** — legacy catalogue rows where the value is
    opaque-referenced by many other tables:
    ``roles``, ``permissions``, ``books``, ``categories``, ``authors``,
    ``discover_seasonal``.
  * **BigInteger BIGSERIAL** — append-only / high-volume rows:
    ``user_downloads`` and the deprecated legacy tables (``admins``,
    ``users``, ``users_profiles``, ``banned_users``, ``notification_outbox``).

The consequence was a pair of **lossy sideways casts** in the historic
id-typing migrations:

  * ``0034_id_type_harmonization.py`` / ``0038_id_type_harmonization.py`` —
    ``book_id::integer`` and ``::varchar(36)``.  These are documented
    history and are **not** re-run or re-cast.

Decision (Phase 2)
------------------
* No legacy table is re-keyed (UUID-ification of millions of rows is a
  full data-migration with no immediate ROI and high risk).
* **No new Integer/BigInteger PKs** are introduced by new migrations or
  models — new tables must use ``String(36)`` UUID PKs.
* ``roles.slug`` is the one constraint that actively blocked per-tenant
  reuse; it is now unique per ``(tenant_id, slug)`` (see migration 0046)
  instead of globally unique.
* Cross-reference FKs (``book_id``, ``category_id``, ``user_id``) keep the
  legacy numeric type of the referenced table's PK — see
  :class:`~infrastructure.database.book_models.BookModel`.

Mapping
-------
The authoritative table is generated automatically by ``table()`.
"""

from __future__ import annotations

from dataclasses import dataclass

# Tables that keep a legacy integer PK (SERIAL/BIGSERIAL) by design.
LEGACY_INTEGER_PK_TABLES: dict[str, str] = {
    # Integer SERIAL — catalogue references.
    "roles": "Integer SERIAL",
    "permissions": "Integer SERIAL",
    "books": "Integer SERIAL",
    "categories": "Integer SERIAL",
    "authors": "Integer SERIAL",
    "discover_seasonal": "Integer SERIAL",
    # BigInteger SERIAL — volume / legacy.
    "user_downloads": "BigInteger SERIAL",
    "admins": "BigInteger SERIAL",
    "users": "BigInteger SERIAL",
    "users_profiles": "BigInteger SERIAL",
    "banned_users": "BigInteger SERIAL",
    "daily_download_queue": "BigInteger SERIAL",
    "admin_audit_log": "BigInteger SERIAL",
    "notification_outbox": "BigInteger SERIAL",
}

# Tables that own a UUID-36 PK by convention (invariant going forward).
UUID_PK_TABLES: frozenset[str] = frozenset(
    {
        "tenants",
        "user_accounts",
        "user_identities",
        "user_sessions",
        "recovery_codes",
        "user_totp",
        "conversations",
        "chat_messages",
        "reader_bookmarks",
        "reader_notes",
        "reading_progress",
        "reviews",
        "notifications",
        "notification_preferences",
        "user_gamification",
        "daily_checkins",
        "achievements",
        "user_achievements",
        "content_reports",
        "self_pub_submissions",
        "book_ingestion_jobs",
        "book_requests",
        "vocabulary_words",
        "vocabulary_reviews",
    }
)


@dataclass(frozen=True)
class PrimaryKeyPolicy:
    """The primary-key strategy for a table."""

    table: str
    scheme: str
    rationale: str


def table() -> list[PrimaryKeyPolicy]:
    """Return the documented PK strategy for every multi-tenant table."""
    return [
        PrimaryKeyPolicy(
            t,
            "UUID-36",
            "tenant-scoped identity; single global namespace per tenant",
        )
        for t in sorted(UUID_PK_TABLES)
    ] + [
        PrimaryKeyPolicy(t, scheme, "legacy numeric key; stable contract, NOT re-keyed (F-13)")
        for t, scheme in sorted(LEGACY_INTEGER_PK_TABLES.items())
    ]
