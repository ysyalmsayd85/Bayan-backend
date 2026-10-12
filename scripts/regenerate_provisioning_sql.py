"""Regenerate ``neon_database.sql`` — the canonical Neon provisioning schema.

THIS FILE IS GENERATED — do not hand-edit it.  Any schema change must ship
as an Alembic migration first, then this script is re-run.

The bulk of the output is compiled from the ORM metadata that Alembic targets
(``Base.metadata``), which is why this is deterministic and needs no live
database:

* every ORM table/constraint/index (``CREATE TABLE``/``CREATE INDEX``), plus
* the migration-only legacy objects that were never ORM models
  (``users_logs`` + its indexes, and the deprecated columns added by
  migration 0033), plus
* the non-ORM runtime objects: ``pg_trgm``/``unaccent`` extensions, the
  ``arabic_ext`` text-search configuration + ``books`` FTS trigger, and the
  48-category seed.

Why not ``alembic upgrade head --sql`` (offline mode): several migrations
introspect the live database (``sa.inspect(op.get_bind())``) at upgrade time,
which is undefined in offline mode.

Usage::

    python scripts/regenerate_provisioning_sql.py

Writes ``neon_database.sql`` at the repository root; CI diffs it to guard
against drift (``.github/workflows/ci.yml`` → ``provisioning-sql``).
"""

from __future__ import annotations

import pkgutil
import sys
from pathlib import Path

from sqlalchemy import MetaData, create_mock_engine

# Extensions the schema depends on: ``pg_trgm`` backs the ``gin_trgm_ops``
# GIN indexes, ``unaccent`` backs the ``arabic_ext`` text-search config.
_PROVISIONING_EXTENSIONS = ("pg_trgm", "unaccent")

# Migration-only legacy objects absent from ORM metadata.  The deprecated
# Telegram-era table/columns below are created by the migration chain
# (0003/0019/0033) but were never declared as ORM models, so they are emitted
# here explicitly to keep the provisioning schema a superset of a database
# built by ``alembic upgrade head``.  All statements are idempotent.
_LEGACY_RECONCILIATION_SQL = """\
-- ── 3. Legacy reconciliation (migration-only objects absent from the ORM) ──
CREATE TABLE IF NOT EXISTS users_logs (
    id          BIGSERIAL       PRIMARY KEY,
    user_id     BIGINT,
    action      TEXT            NOT NULL,
    details     JSONB,
    username    TEXT,
    full_name   TEXT,
    "timestamp" TIMESTAMPTZ     DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_logs_user_id_timestamp
    ON users_logs (user_id, "timestamp" DESC);
CREATE INDEX IF NOT EXISTS idx_users_logs_timestamp
    ON users_logs ("timestamp" DESC);

ALTER TABLE users_profiles ADD COLUMN IF NOT EXISTS language_code TEXT;
ALTER TABLE users_profiles ADD COLUMN IF NOT EXISTS current_page INTEGER NOT NULL DEFAULT 0;
ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS reason TEXT;
ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS banned_by BIGINT;
ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS banned_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;
ALTER TABLE admin_audit_log ADD COLUMN IF NOT EXISTS payload JSONB;
ALTER TABLE admin_audit_log ADD COLUMN IF NOT EXISTS occurred_at TIMESTAMPTZ;

-- Legacy integrity constraints the migrations install but the ORM omits
-- (migrations 0022 and 0046).  Dropped-then-added so the block is idempotent.
ALTER TABLE admins DROP CONSTRAINT IF EXISTS fk_admins_added_by;
ALTER TABLE admins ADD CONSTRAINT fk_admins_added_by
    FOREIGN KEY (added_by) REFERENCES admins (user_id) ON DELETE SET NULL;

ALTER TABLE books DROP CONSTRAINT IF EXISTS fk_books_submitted_by;
ALTER TABLE books ADD CONSTRAINT fk_books_submitted_by
    FOREIGN KEY (submitted_by) REFERENCES user_accounts (id) ON DELETE SET NULL NOT VALID;
"""

# Arabic-aware FTS objects that live outside ORM metadata (mirrors migrations
# 0033 ``_get_fts_trigger_statements`` and 0036 ``arabic_ext`` tuning).  The
# ORM only models the ``books.search_vector`` column; this recreates the
# config + trigger that actually populate it.
_ARABIC_FTS_SQL = """\
-- ── 4. Arabic-aware full-text search (mirrors migrations 0033 + 0036) ─────
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = 'arabic_ext') THEN
        CREATE TEXT SEARCH CONFIGURATION arabic_ext (COPY = pg_catalog.simple);
    END IF;
END;
$$;

ALTER TEXT SEARCH CONFIGURATION arabic_ext
    ALTER MAPPING FOR hword, hword_part, word
    WITH unaccent, simple;

CREATE OR REPLACE FUNCTION fn_books_update_search_vector()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('arabic_ext', COALESCE(NEW.title,  '')), 'A') ||
        setweight(to_tsvector('arabic_ext', COALESCE(NEW.author, '')), 'B') ||
        setweight(to_tsvector('arabic_ext', COALESCE(NEW.tags,   '')), 'C');
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_books_search_vector ON books;

CREATE TRIGGER trg_books_search_vector
    BEFORE INSERT OR UPDATE OF title, author, tags
    ON books
    FOR EACH ROW
    EXECUTE FUNCTION fn_books_update_search_vector();
"""

# Reference catalog rows (mirrors ``database/seeds/initial_data.sql`` and the
# seed in migration 0033).  Idempotent via ``ON CONFLICT (id) DO NOTHING``.
_CATEGORY_SEED_SQL = """\
-- ── 5. Seed: 48 Arabic categories (mirrors database/seeds/initial_data.sql) ─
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
ON CONFLICT (id) DO NOTHING;
"""


def _load_all_models() -> MetaData:
    """Import every model module so its tables register on Base.metadata."""
    import infrastructure.database as db_pkg
    from infrastructure.database import models as _models
    from infrastructure.database import models as base_module_holder  # noqa: F401

    for mod in list(pkgutil.iter_modules(db_pkg.__path__)):
        __import__(f"infrastructure.database.{mod.name}")

    return _models.Base.metadata


def _render_index(index: object, dialect: object) -> str:
    """Render one ``CREATE INDEX`` statement, made idempotent."""
    from sqlalchemy.schema import CreateIndex

    sql = str(CreateIndex(index).compile(dialect=dialect)).strip()
    for prefix in ("CREATE UNIQUE INDEX ", "CREATE INDEX "):
        if sql.startswith(prefix):
            sql = f"{prefix}IF NOT EXISTS {sql[len(prefix) :]}"
            break
    return sql + ";"


def _render_schema(metadata: MetaData) -> str:
    from sqlalchemy.schema import CreateTable

    lines: list[str] = []
    lines.append("-- ─────────────────────────────────────────────────────────────────────────")
    lines.append("-- Bayan — canonical provisioning schema (GENERATED)")
    lines.append("-- Source: infrastructure/database ORM metadata (Base.metadata) + the")
    lines.append("--         non-ORM objects the migrations install (extensions, legacy")
    lines.append("--         users_logs/columns, Arabic FTS, category seed).  Target Postgres.")
    lines.append(
        "-- Do NOT hand-edit.  Change schema via Alembic migrations, then run scripts/regenerate_provisioning_sql.py."
    )
    lines.append(f"-- Generated: orm_tables={len(metadata.tables)} + 1 legacy (users_logs)")
    lines.append("-- ─────────────────────────────────────────────────────────────────────────")
    lines.append("")
    lines.append("-- ── 1. Extensions required by the schema below ────────────────────────────")
    for ext in _PROVISIONING_EXTENSIONS:
        lines.append(f"CREATE EXTENSION IF NOT EXISTS {ext};")
    lines.append("")
    lines.append("-- ── 2. Tables, constraints, and indexes (from ORM metadata) ───────────────")
    lines.append("")

    engine = create_mock_engine("postgresql://", executor=lambda sql, *a, **k: None)
    dialect = engine.dialect

    for table in metadata.sorted_tables:
        compiled = str(CreateTable(table).compile(dialect=dialect)).strip()
        lines.append(compiled.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1) + ";")
        for index in sorted(table.indexes, key=lambda i: i.name or ""):
            lines.append(_render_index(index, dialect))
        lines.append("")

    lines.append(_LEGACY_RECONCILIATION_SQL)
    lines.append("")
    lines.append(_ARABIC_FTS_SQL)
    lines.append("")
    lines.append(_CATEGORY_SEED_SQL)
    return "\n".join(lines)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))

    metadata = _load_all_models()
    rendered = _render_schema(metadata)
    target = root / "neon_database.sql"
    target.write_text(rendered, encoding="utf-8")
    print(f"Wrote {target} ({len(metadata.tables)} ORM tables + 1 legacy)")


if __name__ == "__main__":
    main()
