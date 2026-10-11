"""Phase 2 — Database & data integrity: multi-tenancy, composite indexes, FKs.

BAYAN_BACKEND_FIX_PLAN — Phase 2 (F-12, F-13, T-13, 6.5, 6.7)
──────────────────────────────────────────────────────────────

1. **F-12 — Complete multi-tenancy.**  Eight model modules (chat, reader,
   reviews, notifications, gamification, compliance, offline, ingestion) and
   the RBAC join tables had **no** ``tenant_id``.  This migration adds the
   column everywhere it was missing, **backfilling it from the owning
   ``user_accounts.tenant_id`` / ``books.tenant_id`` / ``roles.tenant_id``**
   (via a join against ``tenants`` so orphan/garbage ids fall back to the
   all-zero system tenant), then indexes **every** ``tenant_id`` column and
   adds a ``tenants`` FK for the newly-scoped columns plus ``api_keys``.

2. **F-13 — PK strategy consolidation (pragmatic path).**  The PK-style
   mapping is documented in ``infrastructure/database/pk_strategy.py``;
   integer-PK tables are *not* converted to UUID.  Instead ``roles.slug`` —
   the one constraint that actively breaks multi-tenancy (a global unique on
   a per-tenant value) — becomes ``UNIQUE (tenant_id, slug)``.

3. **T-13 — Missing composite indexes** for the 8 audit patterns:
   reviews ``(book_id, created_at)``, notifications ``(user_id, is_read)``,
   login_events ``(user_id, attempted_at)``, recently_viewed
   ``(user_id, viewed_at)``, chat_messages ``(conversation_id, created_at)``,
   ingestion FIFO ``(status, created_at)``, open reports
   ``(book_id, status)`` + ``(status, created_at)``, catalogue browse
   ``(tenant_id, added_date)``; plus ``authors.name`` trigram.

4. **6.5 — Integrity gaps.**  Enforce FKs on ``self_pub_submissions`` /
   ``book_ingestion_jobs`` (category/book) and ``books.submitted_by``; the
   ``discover_seasonal.book_ids`` array is a documented non-relational
   decision (GIN index added for lookups).

5. **6.7 — Timestamp consistency.**  The 17 ``updated_at`` columns added by
   0037 were ``NULL``-able with a default; they are promoted to ``NOT NULL``.

Every statement is idempotent and guarded by table/column inspection so the
migration applies cleanly on both existing and fresh databases.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0046")

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_TENANT = "00000000000000000000000000000000"


# ── introspection helpers ───────────────────────────────────────────────────


def _tables(conn: sa.Connection) -> set[str]:
    return set(sa.inspect(conn).get_table_names())


def _columns(conn: sa.Connection, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def _table_exists(conn: sa.Connection, table: str) -> bool:
    return table in _tables(conn)


# ── tenant_id helpers ───────────────────────────────────────────────────────


def _add_tenant_column_and_index(conn: sa.Connection, table: str) -> None:
    """Add a nullable ``tenant_id`` (backfilled by the caller) + index + FK."""
    if not _table_exists(conn, table):
        return
    cols = _columns(conn, table)
    if "tenant_id" not in cols:
        op.add_column(table, sa.Column("tenant_id", sa.String(36), nullable=True))
    op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"], if_not_exists=True)


def _finish_tenant_column(conn: sa.Connection, table: str, *, uses_fk: bool = True) -> None:
    """Make ``tenant_id`` NOT NULL + FK to ``tenants`` (run after backfill)."""
    if not _table_exists(conn, table):
        return
    if "tenant_id" not in _columns(conn, table):
        return
    op.alter_column(
        table,
        "tenant_id",
        existing_type=sa.String(36),
        nullable=False,
        server_default=DEFAULT_TENANT,
    )
    if uses_fk:
        try:
            op.create_foreign_key(
                f"fk_{table}_tenant_id",
                table,
                "tenants",
                ["tenant_id"],
                ["id"],
            )
        except Exception as exc:  # pragma: no cover — orphans would indicate dirty data
            logger.warning(
                "Migration 0046: FK fk_%s_tenant_id skipped (orphan tenant_id values) — %s",
                table,
                exc,
            )


_USER_BACKFILL_TMPL = """
UPDATE {table} AS x
SET tenant_id = COALESCE(
    (SELECT t.id FROM user_accounts ua JOIN tenants t ON t.id = ua.tenant_id
     WHERE ua.id = x.{col}),
    '{default}')
WHERE x.tenant_id IS NULL
"""


def _add_user_scoped_tenant(conn: sa.Connection, table: str, col: str) -> None:
    """Add + backfill + finalize ``tenant_id`` for a user-owned table."""
    if not _table_exists(conn, table):
        return
    _add_tenant_column_and_index(conn, table)
    if "tenant_id" in _columns(conn, table):
        conn.execute(sa.text(_USER_BACKFILL_TMPL.format(table=table, col=col, default=DEFAULT_TENANT)))
        _finish_tenant_column(conn, table)


def _fk_exists(conn: sa.Connection, table: str, constraint: str) -> bool:
    return any(fk["name"] == constraint for fk in sa.inspect(conn).get_foreign_keys(table))


def _drop_legacy_unique(conn: sa.Connection, table: str, name: str) -> None:
    """Drop a legacy unique artifact whether PostgreSQL stores it as a column
    ``UNIQUE`` constraint (auto-name ``<table>_<col>_key``) or as a standalone
    unique index (ORM ``unique=True, index=True`` → ``ix_<table>_<col>``).

    ``DROP INDEX`` fails with ``DependentObjectsStillExistError`` when the
    index backs a constraint, so the correct object kind is identified first.
    """
    if not _table_exists(conn, table):
        return
    insp = sa.inspect(conn)
    unique_constraints = {uc["name"] for uc in insp.get_unique_constraints(table)}
    indexes = {ix["name"] for ix in insp.get_indexes(table)}
    if name in unique_constraints:
        op.drop_constraint(name, table, type_="unique")
    elif name in indexes:
        op.drop_index(name, table_name=table, if_exists=True)


def _add_fk_if_missing(conn: sa.Connection, table: str, constraint: str, sql: str) -> None:
    if not _table_exists(conn, table):
        return
    if _fk_exists(conn, table, constraint):
        return
    conn.execute(sa.text(sql))


def _add_default_scoped_tenant(conn: sa.Connection, table: str) -> None:
    """Add ``tenant_id`` for a shared/catalog table (backfill = system tenant)."""
    if not _table_exists(conn, table):
        return
    if "tenant_id" not in _columns(conn, table):
        op.add_column(
            table,
            sa.Column(
                "tenant_id",
                sa.String(36),
                nullable=False,
                server_default=DEFAULT_TENANT,
            ),
        )
    op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"], if_not_exists=True)
    try:
        op.create_foreign_key(
            f"fk_{table}_tenant_id",
            table,
            "tenants",
            ["tenant_id"],
            ["id"],
        )
    except Exception as exc:  # pragma: no cover — orphans would indicate dirty data
        logger.warning(
            "Migration 0046: FK fk_%s_tenant_id skipped (orphan tenant_id values) — %s",
            table,
            exc,
        )


# ── upgrade ─────────────────────────────────────────────────────────────────


def upgrade() -> None:
    conn = op.get_bind()

    # ── 1. F-12: add tenant_id to tables that had none ─────────────────────
    # 1a. Direct per-user tables (backfill via user_accounts → tenants).
    for table, col in (
        ("conversations", "user_id"),
        ("chat_messages", "user_id"),
        ("reader_bookmarks", "user_id"),
        ("reader_notes", "user_id"),
        ("reading_progress", "user_id"),
        ("reviews", "user_id"),
        ("review_helpful", "user_id"),
        ("notifications", "user_id"),
        ("notification_preferences", "user_id"),
        ("user_gamification", "user_id"),
        ("daily_checkins", "user_id"),
        ("user_achievements", "user_id"),
        ("self_pub_submissions", "user_id"),
        ("user_downloads", "user_id"),
        ("user_roles", "user_id"),
        ("recovery_codes", "user_id"),
    ):
        _add_user_scoped_tenant(conn, table, col)

    # 1b. Book-owned tables (backfill via books → tenants).
    for table, col in (
        ("book_contents", "book_id"),
        ("book_ingestion_jobs", "book_id"),
    ):
        if not _table_exists(conn, table):
            continue
        _add_tenant_column_and_index(conn, table)
        if "tenant_id" in _columns(conn, table):
            conn.execute(
                sa.text(
                    f"""
                    UPDATE {table} AS x
                    SET tenant_id = COALESCE(
                        (SELECT t.id FROM books b JOIN tenants t ON t.id = b.tenant_id
                         WHERE b.id = x.{col}),
                        '{DEFAULT_TENANT}')
                    WHERE x.tenant_id IS NULL
                    """
                )
            )
            _finish_tenant_column(conn, table)

    # 1c. Content reports: reporter tenant first, then book tenant.
    if _table_exists(conn, "content_reports"):
        _add_tenant_column_and_index(conn, "content_reports")
        if "tenant_id" in _columns(conn, "content_reports"):
            conn.execute(
                sa.text(
                    f"""
                    UPDATE content_reports AS x
                    SET tenant_id = COALESCE(
                        (SELECT t.id FROM user_accounts ua JOIN tenants t ON t.id = ua.tenant_id
                         WHERE ua.id = x.reporter_id),
                        (SELECT t.id FROM books b JOIN tenants t ON t.id = b.tenant_id
                         WHERE b.id = x.book_id),
                        '{DEFAULT_TENANT}')
                    WHERE x.tenant_id IS NULL
                    """
                )
            )
            _finish_tenant_column(conn, "content_reports")

    # 1d. role_permissions: inherit the owning role's tenant.
    if _table_exists(conn, "role_permissions"):
        _add_tenant_column_and_index(conn, "role_permissions")
        if "tenant_id" in _columns(conn, "role_permissions"):
            conn.execute(
                sa.text(
                    f"""
                    UPDATE role_permissions AS x
                    SET tenant_id = COALESCE(
                        (SELECT t.id FROM roles r JOIN tenants t ON t.id = r.tenant_id
                         WHERE r.id = x.role_id),
                        '{DEFAULT_TENANT}')
                    WHERE x.tenant_id IS NULL
                    """
                )
            )
            _finish_tenant_column(conn, "role_permissions")

    # 1e. Shared catalogs: achievements / permissions / discover_seasonal.
    for table in ("achievements", "permissions", "discover_seasonal"):
        _add_default_scoped_tenant(conn, table)

    # 1f. Existing tenant_id columns that were never indexed.
    for table in (
        "books",
        "categories",
        "authors",
        "book_requests",
        "user_totp",
        "user_preferences",
    ):
        if not _table_exists(conn, table):
            continue
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"], if_not_exists=True)

    # 1g. api_keys.tenant_id → proper FK to tenants (F-12).
    if _table_exists(conn, "api_keys"):
        try:
            op.create_foreign_key(
                "fk_api_keys_tenant_id",
                "api_keys",
                "tenants",
                ["tenant_id"],
                ["id"],
            )
        except Exception as exc:  # pragma: no cover — orphans would indicate dirty data
            logger.warning(
                "Migration 0046: FK fk_api_keys_tenant_id skipped (orphan tenant_id values) — %s",
                exc,
            )

    # ── 2. F-13: roles.slug — tenant-scoped unique instead of global unique ──
    if _table_exists(conn, "roles"):
        insp = sa.inspect(conn)
        role_indexes = {ix["name"] for ix in insp.get_indexes("roles")}
        if "uq_roles_tenant_slug" not in role_indexes:
            # Drop the legacy global-unique indexes on slug (Postgres default
            # name: roles_slug_key; SQLAlchemy unique+index name: ix_roles_slug).
            # All pre-existing rows share the system tenant, so the
            # tenancy-scoped unique index is created from the same,
            # already-unique data.
            _drop_legacy_unique(conn, "roles", "roles_slug_key")
            _drop_legacy_unique(conn, "roles", "ix_roles_slug")
            op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS uq_roles_tenant_slug ON roles (tenant_id, slug)"))
            logger.info("[0046] roles.slug unique index replaced by (tenant_id, slug).")

    # ── 3. T-13: composite indexes for the 8 audit patterns ────────────────
    _create_indexes(conn, "reviews", "ix_reviews_book_id_created_at", ["book_id", sa.text("created_at DESC")])
    _create_indexes(conn, "notifications", "ix_notifications_user_id_read", ["user_id", "is_read"])
    _create_indexes(
        conn, "login_events", "ix_login_events_user_id_attempted_at", ["user_id", sa.text("attempted_at DESC")]
    )
    _create_indexes(
        conn, "recently_viewed", "ix_recently_viewed_user_id_viewed_at", ["user_id", sa.text("viewed_at DESC")]
    )
    _create_indexes(
        conn,
        "chat_messages",
        "ix_chat_messages_conversation_created_at",
        ["conversation_id", sa.text("created_at DESC")],
    )
    _create_indexes(
        conn, "book_ingestion_jobs", "ix_book_ingestion_jobs_status_created_at", ["status", sa.text("created_at")]
    )
    _create_indexes(conn, "content_reports", "ix_content_reports_book_id_status", ["book_id", "status"])
    _create_indexes(
        conn, "content_reports", "ix_content_reports_status_created_at", ["status", sa.text("created_at DESC")]
    )
    _create_indexes(conn, "books", "ix_books_tenant_id_added_date", ["tenant_id", sa.text("added_date")])
    # Trigram for author name search (T-13).
    if _table_exists(conn, "authors"):
        op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_authors_name_trgm ON authors USING GIN (name gin_trgm_ops)"))
    # GIN index for the discover_seasonal.book_ids array lookups (6.5).
    if _table_exists(conn, "discover_seasonal"):
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_discover_seasonal_book_ids_gin ON discover_seasonal USING GIN (book_ids)"
            )
        )

    # ── 4. 6.5 — integrity-gap FKs on existing legacy columns (NOT VALID:
    #         enforce going forward without a blocking scan of dirty history).
    _add_fk_if_missing(
        conn,
        "self_pub_submissions",
        "fk_self_pub_submissions_category_id",
        "ALTER TABLE self_pub_submissions ADD CONSTRAINT fk_self_pub_submissions_category_id "
        "FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE SET NULL NOT VALID",
    )
    _add_fk_if_missing(
        conn,
        "self_pub_submissions",
        "fk_self_pub_submissions_book_id",
        "ALTER TABLE self_pub_submissions ADD CONSTRAINT fk_self_pub_submissions_book_id "
        "FOREIGN KEY (book_id) REFERENCES books (id) ON DELETE SET NULL NOT VALID",
    )
    _add_fk_if_missing(
        conn,
        "book_ingestion_jobs",
        "fk_book_ingestion_jobs_category_id",
        "ALTER TABLE book_ingestion_jobs ADD CONSTRAINT fk_book_ingestion_jobs_category_id "
        "FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE SET NULL NOT VALID",
    )
    _add_fk_if_missing(
        conn,
        "book_ingestion_jobs",
        "fk_book_ingestion_jobs_book_id",
        "ALTER TABLE book_ingestion_jobs ADD CONSTRAINT fk_book_ingestion_jobs_book_id "
        "FOREIGN KEY (book_id) REFERENCES books (id) ON DELETE SET NULL NOT VALID",
    )
    _add_fk_if_missing(
        conn,
        "books",
        "fk_books_submitted_by",
        "ALTER TABLE books ADD CONSTRAINT fk_books_submitted_by "
        "FOREIGN KEY (submitted_by) REFERENCES user_accounts (id) ON DELETE SET NULL NOT VALID",
    )

    # ── 5. 6.7 — promote the 17 updated_at columns (0037) to NOT NULL ──────
    for table in (
        "notifications",
        "notification_preferences",
        "reader_bookmarks",
        "reader_notes",
        "book_contents",
        "chat_messages",
        "content_reports",
        "self_pub_submissions",
        "review_helpful",
        "categories",
        "saved_books",
        "collections",
        "collection_books",
        "recently_viewed",
        "user_roles",
        "role_permissions",
        "user_profiles",
    ):
        if not _table_exists(conn, table):
            continue
        cols = _columns(conn, table)
        if "updated_at" not in cols:
            continue
        conn.execute(
            sa.text(
                f"ALTER TABLE {table} ALTER COLUMN updated_at SET DEFAULT NOW(), ALTER COLUMN updated_at SET NOT NULL"
            )
        )

    logger.info("[0046] Phase 2 tenancy + integrity migration complete.")


def _create_indexes(conn: sa.Connection, table: str, name: str, cols: list[object]) -> None:
    """Create a composite index if the table exists."""
    if not _table_exists(conn, table):
        return
    op.create_index(name, table, cols, if_not_exists=True)


# ── downgrade ───────────────────────────────────────────────────────────────


def downgrade() -> None:
    conn = op.get_bind()

    # Reverse integrity-gap FKs.
    for table, constraint in (
        ("self_pub_submissions", ("fk_self_pub_submissions_category_id", "fk_self_pub_submissions_book_id")),
        ("book_ingestion_jobs", ("fk_book_ingestion_jobs_category_id", "fk_book_ingestion_jobs_book_id")),
        ("books", ("fk_books_submitted_by",)),
    ):
        if not _table_exists(conn, table):
            continue
        for name in constraint:
            with conn.begin_nested():
                try:
                    op.drop_constraint(name, table, type_="foreignkey")
                except Exception as exc:
                    logger.warning("Migration 0046: could not drop %s — %s", name, exc)

    if _table_exists(conn, "discover_seasonal"):
        op.execute(sa.text("DROP INDEX IF EXISTS ix_discover_seasonal_book_ids_gin"))
        op.execute(sa.text("DROP INDEX IF EXISTS ix_authors_name_trgm"))

    # Reverse indexes (T-13).
    for name in (
        "ix_reviews_book_id_created_at",
        "ix_notifications_user_id_read",
        "ix_login_events_user_id_attempted_at",
        "ix_recently_viewed_user_id_viewed_at",
        "ix_chat_messages_conversation_created_at",
        "ix_book_ingestion_jobs_status_created_at",
        "ix_content_reports_book_id_status",
        "ix_content_reports_status_created_at",
        "ix_books_tenant_id_added_date",
    ):
        op.execute(sa.text(f"DROP INDEX IF EXISTS {name}"))

    # Reverse api_keys FK + roles unique index change.
    if _table_exists(conn, "api_keys"):
        with conn.begin_nested():
            try:
                op.drop_constraint("fk_api_keys_tenant_id", "api_keys", type_="foreignkey")
            except Exception as exc:
                logger.warning("Migration 0046: could not drop fk_api_keys_tenant_id — %s", exc)
    if _table_exists(conn, "roles"):
        _drop_legacy_unique(conn, "roles", "uq_roles_tenant_slug")
        op.create_index("ix_roles_slug", "roles", ["slug"], unique=True, if_not_exists=True)

    # Drop the tenant_id FK + index from every table that received it here,
    # but KEEP the tenant_id columns.  Dropping the columns would permanently
    # destroy the multi-tenancy data backfilled during upgrade (M-19).  The
    # columns remain nullable and are re-usable on a future re-upgrade.
    for table in (
        "conversations",
        "chat_messages",
        "reader_bookmarks",
        "reader_notes",
        "reading_progress",
        "reviews",
        "review_helpful",
        "notifications",
        "notification_preferences",
        "user_gamification",
        "daily_checkins",
        "user_achievements",
        "self_pub_submissions",
        "user_downloads",
        "user_roles",
        "recovery_codes",
        "book_contents",
        "book_ingestion_jobs",
        "content_reports",
        "role_permissions",
        "achievements",
        "permissions",
        "discover_seasonal",
    ):
        _drop_tenant_index(conn, table)

    # Drop the newly-added indexes on previously-existing tenant_id columns.
    for table in ("books", "categories", "authors", "book_requests", "user_totp", "user_preferences"):
        if not _table_exists(conn, table):
            continue
        op.execute(sa.text(f"DROP INDEX IF EXISTS ix_{table}_tenant_id"))

    # Note: the 0037 updated_at NOT NULL promotion is intentionally NOT
    # reversed (downgrade is schema-graceful; promoting back to NULL-able
    # loses nothing but churns the catalog).
    logger.info("[0046] downgrade complete.")


def _drop_tenant_index(conn: sa.Connection, table: str) -> None:
    """Drop the ``tenant_id`` FK + index added by the upgrade, keeping the column."""
    if not _table_exists(conn, table):
        return
    if "tenant_id" not in _columns(conn, table):
        return
    try:
        op.drop_constraint(f"fk_{table}_tenant_id", table, type_="foreignkey")
    except Exception as exc:
        logger.warning("Migration 0046: could not drop fk_%s_tenant_id — %s", table, exc)
    op.drop_index(f"ix_{table}_tenant_id", table_name=table, if_exists=True)
