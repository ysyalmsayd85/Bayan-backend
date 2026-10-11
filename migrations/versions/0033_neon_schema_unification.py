"""Neon schema unification — capture all tables from neon_database.sql.

This migration closes the gap between the Alembic-managed schema and the
full ``neon_database.sql`` reference schema:

  1. Creates required PostgreSQL extensions.
  2. Ensures all legacy/pre-existing tables that were never tracked by
     Alembic have proper definitions.
  3. Adds missing columns and constraints found in the reference schema.
  4. Adds the full-text search (FTS) trigger on ``books``.
  5. Adds missing indexes per the reference schema.
  6. Seeds the 48 category rows.

Idempotent — safe to run against an already-fully-migrated database.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0033")

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


@contextlib.contextmanager
def _safe_step(conn: sa.Connection, label: str) -> object:
    """Run a body inside a SAVEPOINT so a failure never aborts the transaction."""
    try:
        with conn.begin_nested():
            yield
    except Exception as exc:
        logger.warning("Migration 0033: step '%s' failed and was skipped — %s", label, exc)


def _get_extensions() -> list[str]:
    return ["pg_trgm", "unaccent"]


def _get_legacy_tables() -> dict[str, str]:
    return {
        "categories": """
            CREATE TABLE IF NOT EXISTS categories (
                id          SERIAL          PRIMARY KEY,
                name        TEXT            NOT NULL,
                parent_id   INTEGER         REFERENCES categories (id) ON DELETE CASCADE,
                tenant_id   VARCHAR(36)     DEFAULT '00000000000000000000000000000000'
            )
        """,
        "books": """
            CREATE TABLE IF NOT EXISTS books (
                id              SERIAL          PRIMARY KEY,
                title           TEXT            NOT NULL,
                author          TEXT,
                description     TEXT,
                category_id     INTEGER         REFERENCES categories (id) ON DELETE SET NULL,
                file_url        TEXT,
                cover_url       TEXT,
                file_id         TEXT,
                file_unique_id  TEXT,
                file_size       REAL,
                tags            TEXT,
                added_date      TIMESTAMPTZ     DEFAULT CURRENT_TIMESTAMP,
                book_hash       TEXT            UNIQUE,
                work_key        TEXT,
                source_url      TEXT,
                views           INTEGER         DEFAULT 0,
                downloads       INTEGER         DEFAULT 0,
                pub_year        INTEGER,
                license_type    VARCHAR(50),
                license_url     TEXT,
                provenance_source VARCHAR(100),
                access_type     VARCHAR(20)     DEFAULT 'open',
                submitted_by    VARCHAR(36),
                tenant_id       VARCHAR(36)     DEFAULT '00000000000000000000000000000000',
                search_vector   TSVECTOR
            )
        """,
        "book_requests": """
            CREATE TABLE IF NOT EXISTS book_requests (
                id              VARCHAR(36)     PRIMARY KEY,
                user_id         VARCHAR(36)     NOT NULL
                                                REFERENCES user_accounts (id) ON DELETE CASCADE,
                book_id         INTEGER         REFERENCES books (id) ON DELETE CASCADE,
                status          VARCHAR(50)     DEFAULT 'pending',
                requested_at    TIMESTAMPTZ     DEFAULT CURRENT_TIMESTAMP,
                tenant_id       VARCHAR(36)     DEFAULT '00000000000000000000000000000000',
                title           TEXT            DEFAULT '',
                author          TEXT            DEFAULT '',
                notes           TEXT            DEFAULT '',
                UNIQUE (user_id, book_id)
            )
        """,
        "users_logs": """
            CREATE TABLE IF NOT EXISTS users_logs (
                id          BIGSERIAL       PRIMARY KEY,
                user_id     BIGINT,
                action      TEXT            NOT NULL,
                details     JSONB,
                username    TEXT,
                full_name   TEXT,
                timestamp   TIMESTAMPTZ     DEFAULT CURRENT_TIMESTAMP
            )
        """,
    }


def _get_legacy_indexes() -> list[str]:
    return [
        "CREATE INDEX IF NOT EXISTS idx_categories_parent_id ON categories (parent_id)",
        "CREATE INDEX IF NOT EXISTS idx_books_category_id ON books (category_id)",
        "CREATE INDEX IF NOT EXISTS idx_books_search_vector ON books USING GIN (search_vector)",
        "CREATE INDEX IF NOT EXISTS idx_books_title_trgm ON books USING GIN (title gin_trgm_ops)",
        "CREATE INDEX IF NOT EXISTS idx_books_author_trgm ON books USING GIN (author gin_trgm_ops)",
        "CREATE INDEX IF NOT EXISTS idx_books_downloads ON books (downloads DESC, views DESC) WHERE file_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_book_requests_user_id ON book_requests (user_id) WHERE status NOT IN ('fulfilled', 'failed')",
        "CREATE INDEX IF NOT EXISTS idx_book_requests_pending ON book_requests (requested_at ASC) WHERE status = 'pending'",
        "CREATE INDEX IF NOT EXISTS idx_users_logs_user_id_timestamp ON users_logs (user_id, timestamp DESC)",
        "CREATE INDEX IF NOT EXISTS idx_users_logs_timestamp ON users_logs (timestamp DESC)",
    ]


def _get_missing_columns() -> list[str]:
    return [
        # FTS: search_vector is dropped by 0033.downgrade, so re-ensure it here
        # (the books table itself is baseline and may already exist).
        "ALTER TABLE books ADD COLUMN IF NOT EXISTS search_vector TSVECTOR",
        # users_profiles: add columns that existing migrations may have missed
        "ALTER TABLE users_profiles ADD COLUMN IF NOT EXISTS language_code TEXT",
        "ALTER TABLE users_profiles ADD COLUMN IF NOT EXISTS current_page INTEGER NOT NULL DEFAULT 0",
        # banned_users: add columns that existing migrations may have missed
        "ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS reason TEXT",
        "ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS banned_by BIGINT",
        "ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS banned_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP",
        # admin_audit_log: add columns from reference schema
        "ALTER TABLE admin_audit_log ADD COLUMN IF NOT EXISTS payload JSONB",
        "ALTER TABLE admin_audit_log ADD COLUMN IF NOT EXISTS occurred_at TIMESTAMPTZ",
    ]


def _get_missing_indexes() -> list[str]:
    return [
        # users_profiles
        "CREATE INDEX IF NOT EXISTS idx_users_profiles_username ON users_profiles (username) WHERE username IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_users_profiles_last_seen_at ON users_profiles (last_seen_at DESC)",
        # admin_audit_log
        "CREATE INDEX IF NOT EXISTS idx_audit_log_occurred_at ON admin_audit_log (occurred_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_audit_log_actor ON admin_audit_log (actor_id, occurred_at DESC) WHERE actor_id IS NOT NULL",
        # daily_download_queue
        "CREATE INDEX IF NOT EXISTS idx_queue_pending_fifo ON daily_download_queue (added_date ASC, id ASC) WHERE status = 'pending'",
        # api_keys
        "CREATE INDEX IF NOT EXISTS idx_api_keys_tenant_id ON api_keys (tenant_id)",
        "CREATE INDEX IF NOT EXISTS idx_api_keys_key_hash ON api_keys (key_hash)",
    ]


def _get_fts_trigger_statements() -> list[str]:
    """Return the FTS trigger DDL as separate, single statements.

    asyncpg cannot prepare multiple statements in a single call, so the
    function creation, trigger drop, and trigger creation must each be
    executed individually.
    """
    return [
        """
        CREATE OR REPLACE FUNCTION fn_books_update_search_vector()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            NEW.search_vector :=
                setweight(to_tsvector('simple', COALESCE(NEW.title,  '')), 'A') ||
                setweight(to_tsvector('simple', COALESCE(NEW.author, '')), 'B') ||
                setweight(to_tsvector('simple', COALESCE(NEW.tags,   '')), 'C');
            RETURN NEW;
        END;
        $$;
        """,
        "DROP TRIGGER IF EXISTS trg_books_search_vector ON books;",
        """
        CREATE TRIGGER trg_books_search_vector
            BEFORE INSERT OR UPDATE OF title, author, tags
            ON books
            FOR EACH ROW
            EXECUTE FUNCTION fn_books_update_search_vector();
        """,
    ]


def _get_category_seed_sql() -> str:
    return """
        INSERT INTO categories (id, name, parent_id) VALUES
            (1,  'أدب وروايات عربية',        NULL),
            (2,  'تطوير الذات والنجاح',      NULL),
            (3,  'الدراسات الإسلامية',        NULL),
            (4,  'العلوم الطبيعية',           NULL),
            (5,  'التاريخ والجغرافيا',        NULL),
            (6,  'الاقتصاد والأعمال',         NULL),
            (7,  'الطب والصحة',              NULL),
            (8,  'الحاسوب والتقنية',         NULL),
            (9,  'اللغات والتعليم',          NULL),
            (10, 'روايات عالمية مترجمة',     1),
            (11, 'أدب عربي',                 1),
            (12, 'خيال علمي وفانتازيا',      1),
            (13, 'أدب بوليسي وجريمة',        1),
            (14, 'قصص قصيرة',                1),
            (15, 'بناء العادات والإنتاجية',   2),
            (16, 'علم النفس والسلوك',        2),
            (17, 'الذكاء العاطفي والعلاقات', 2),
            (18, 'قصص النجاح والسير الذاتية',2),
            (19, 'القرآن الكريم وتفاسيره',   3),
            (20, 'السيرة النبوية والتاريخ الإسلامي', 3),
            (21, 'الحديث النبوي وعلومه',     3),
            (22, 'الفقه والعقيدة',           3),
            (23, 'الرقائق وتزكية النفس',     3),
            (24, 'الفيزياء والفلك',          4),
            (25, 'الكيمياء',                 4),
            (26, 'الرياضيات والإحصاء',       4),
            (27, 'علوم الأرض والبيئة',       4),
            (28, 'الأحياء والوراثة',         4),
            (29, 'تاريخ العالم والحضارات',   5),
            (30, 'التاريخ العربي والإسلامي', 5),
            (31, 'الجغرافيا والخرائط',       5),
            (32, 'أحداث غيرت مجرى التاريخ',  5),
            (33, 'الوعي المالي والاستثمار',  6),
            (34, 'ريادة الأعمال والمشاريع الناشئة', 6),
            (35, 'الإدارة والقيادة',         6),
            (36, 'التسويق والمبيعات',        6),
            (37, 'الطب العام والأمراض',      7),
            (38, 'الصحة النفسية',            7),
            (39, 'التغذية واللياقة البدنية', 7),
            (40, 'الإسعافات الأولية',        7),
            (41, 'أمن المعلومات والشبكات',   8),
            (42, 'البرمجة وهندسة البرمجيات', 8),
            (43, 'الذكاء الاصطناعي وعلوم البيانات', 8),
            (44, 'أنظمة التشغيل والصيانة',   8),
            (45, 'اللغة الإنجليزية',         9),
            (46, 'اللغات الأوروبية',         9),
            (47, 'اللغات الآسيوية',          9),
            (48, 'علوم اللغة العربية',       9)
        ON CONFLICT (id) DO NOTHING
    """


def upgrade() -> None:
    conn = op.get_bind()

    # Every DDL statement below is idempotent (IF NOT EXISTS / ON CONFLICT),
    # so a failure here is a REAL database problem and must not be swallowed —
    # otherwise a half-migrated DB is silently accepted as "done" (P4-2).
    # 1. Extensions
    for ext in _get_extensions():
        conn.execute(sa.text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))

    # 2. Legacy tables (IF NOT EXISTS)
    for table_name, ddl in _get_legacy_tables().items():
        conn.execute(sa.text(ddl))

    # 3. Missing columns
    for ddl in _get_missing_columns():
        conn.execute(sa.text(ddl))

    # 4. Missing indexes
    for ddl in _get_missing_indexes():
        conn.execute(sa.text(ddl))

    # 5. Legacy table indexes (some may already exist from raw DDL)
    for ddl in _get_legacy_indexes():
        conn.execute(sa.text(ddl))

    # 6. FTS trigger (each statement executed separately — asyncpg cannot
    #    prepare multiple statements in a single call)
    for ddl in _get_fts_trigger_statements():
        conn.execute(sa.text(ddl))

    # 7. Seed categories (idempotent)
    conn.execute(sa.text(_get_category_seed_sql()))


def downgrade() -> None:
    conn = op.get_bind()

    # 1. Remove FTS triggers
    with _safe_step(conn, "drop FTS triggers"):
        conn.execute(sa.text("DROP TRIGGER IF EXISTS trg_books_search_vector ON books"))
        conn.execute(sa.text("DROP FUNCTION IF EXISTS fn_books_update_search_vector()"))
        logger.info("Removed FTS trigger and function")

    # 2. Remove FTS index
    with _safe_step(conn, "drop FTS index"):
        conn.execute(sa.text("DROP INDEX IF EXISTS idx_books_fts_search"))
        logger.info("Dropped idx_books_fts_search")

    # 3. Remove FTS configuration columns
    for col in ("search_vector", "search_ar"):
        with _safe_step(conn, f"drop column {col} from books"):
            op.drop_column("books", col)
            logger.info("Dropped column %s from books", col)

    # 4. Remove deprecation comments added in upgrade
    for table in ("categories", "books", "book_requests"):
        with _safe_step(conn, f"clear comment on {table}"):
            conn.execute(sa.text(f"COMMENT ON TABLE {table} IS NULL"))

    # 5. Drop any temporary trigger function if still present
    with _safe_step(conn, "drop fn_books_update_search_vector()"):
        conn.execute(sa.text("DROP FUNCTION IF EXISTS fn_books_update_search_vector()"))

    logger.info("Migration 0033 downgrade complete")
