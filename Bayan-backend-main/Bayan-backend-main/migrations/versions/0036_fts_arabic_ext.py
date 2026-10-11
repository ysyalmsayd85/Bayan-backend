"""Full-text search tuning — switch from 'simple' to 'arabic_ext' config.

Changes:

  1. Creates the ``arabic_ext`` text search configuration (idempotent)
     with ``unaccent`` preprocessing + ``simple`` dictionary as the base
     mapping for all word tokens.  This strips Arabic diacritics before
     lexing while keeping the same low-barrier entry as ``simple``.

  2. Optionally registers Arabic and English Hunspell dictionaries if
     the dictionary files are present on the server.  The Hunspell
     setup is wrapped in try/except so it's safe on systems without
     Hunspell support.

  3. Updates the ``fn_books_update_search_vector()`` trigger function
     to use ``to_tsvector('arabic_ext', ...)`` instead of
     ``to_tsvector('simple', ...)``.

The application-layer search queries in ``sqlalchemy_book_repo.py``
are updated separately to use ``plainto_tsquery('arabic_ext', ...)``.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0036")

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS_CONFIG = "arabic_ext"


def upgrade() -> None:
    conn = op.get_bind()

    # ── 1. Create arabic_ext text search configuration ────────────────────
    conn.execute(
        sa.text(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_ts_config WHERE cfgname = '{_TS_CONFIG}'
            ) THEN
                CREATE TEXT SEARCH CONFIGURATION {_TS_CONFIG}
                    (COPY = pg_catalog.simple);
            END IF;
        END;
        $$;
    """)
    )

    # ── 2. Map word tokens through unaccent + simple ──────────────────────
    # This gives us Arabic diacritic removal while keeping the simple
    # lowercasing behaviour.
    conn.execute(
        sa.text(f"""
        ALTER TEXT SEARCH CONFIGURATION {_TS_CONFIG}
            ALTER MAPPING FOR hword, hword_part, word
            WITH unaccent, simple
    """)
    )

    # ── 3. Optionally add Hunspell dictionaries (best-effort) ─────────────
    # PostgreSQL DDL is transactional: a failed CREATE TEXT SEARCH DICTIONARY
    # aborts the whole transaction. Each attempt runs inside its own
    # savepoint so a missing dictionary file is logged and skipped without
    # poisoning the rest of the migration.
    for lang, dict_name in (("arabic", "arabic"), ("english", "english")):
        try:
            with conn.begin_nested():
                conn.execute(
                    sa.text(f"""
                    CREATE TEXT SEARCH DICTIONARY {lang}_hunspell (
                        TEMPLATE = ispell,
                        DictFile = {dict_name},
                        AffFile = {dict_name},
                        StopWords = {lang}
                    )
                """)
                )
                conn.execute(
                    sa.text(f"""
                    ALTER TEXT SEARCH CONFIGURATION {_TS_CONFIG}
                        ALTER MAPPING FOR hword, hword_part, word
                        WITH unaccent, {lang}_hunspell, simple
                """)
                )
        except Exception as exc:
            logger.info("Hunspell dictionary '%s' not available: %s", lang, exc)

    # ── 4. Update FTS trigger function to use arabic_ext ──────────────────
    # Each statement executed separately — asyncpg cannot prepare multiple
    # statements in a single call.
    _apply_fts_trigger(conn, _TS_CONFIG)


def _apply_fts_trigger(conn: sa.Connection, config: str) -> None:
    """Recreate the FTS trigger using *config*, statement by statement."""
    conn.execute(
        sa.text(f"""
        CREATE OR REPLACE FUNCTION fn_books_update_search_vector()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            NEW.search_vector :=
                setweight(to_tsvector('{config}', COALESCE(NEW.title,  '')), 'A') ||
                setweight(to_tsvector('{config}', COALESCE(NEW.author, '')), 'B') ||
                setweight(to_tsvector('{config}', COALESCE(NEW.tags,   '')), 'C');
            RETURN NEW;
        END;
        $$;
    """)
    )
    conn.execute(sa.text("DROP TRIGGER IF EXISTS trg_books_search_vector ON books;"))
    conn.execute(
        sa.text("""
        CREATE TRIGGER trg_books_search_vector
            BEFORE INSERT OR UPDATE OF title, author, tags
            ON books
            FOR EACH ROW
            EXECUTE FUNCTION fn_books_update_search_vector();
    """)
    )


def downgrade() -> None:
    conn = op.get_bind()

    # Restore trigger to use 'simple'
    _apply_fts_trigger(conn, "simple")

    # Drop custom dictionaries and config
    for lang in ("arabic", "english"):
        try:
            conn.execute(sa.text(f"DROP TEXT SEARCH DICTIONARY IF EXISTS {lang}_hunspell"))
        except Exception as exc:
            logger.info("Could not drop dictionary '%s': %s", lang, exc)
    try:
        conn.execute(sa.text(f"DROP TEXT SEARCH CONFIGURATION IF EXISTS {_TS_CONFIG}"))
    except Exception as exc:
        logger.warning("Could not drop text search config: %s", exc)
