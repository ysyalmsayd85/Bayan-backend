"""Backfill books.search_vector for rows that predate the FTS trigger.

The ``search_vector`` column is maintained by the
``trg_books_search_vector`` trigger (introduced in 0036); the trigger only
fires on ``INSERT`` / ``UPDATE`` of ``title, author, tags``.  Rows that were
created **before** the trigger was installed never had their ``search_vector``
populated, so they can be missing from Arabic full-text search.

This migration recomputes ``search_vector`` for exactly those rows, reusing
the same weighted ``to_tsvector('arabic_ext', ...)`` expression used by the
trigger function ``fn_books_update_search_vector()``.  It is **idempotent**
(only touches rows whose ``search_vector`` is NULL) and safe to run on a
live database — it issues a single batched ``UPDATE`` and does not drop or
recreate any objects.

Notes
-----
- Requires the ``arabic_ext`` text search configuration (created by 0036).
- Uses PostgreSQL's ``COALESCE`` on ``title`` / ``author`` / ``tags`` and the
  same ``setweight('A'|'B'|'C')`` weights so the backfilled vectors rank
  identically to trigger-maintained ones.
- ``search_vector IS NULL`` is the guard: rows the trigger already populated
  are left untouched, keeping the migration cheap and re-runnable.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0041")

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS_CONFIG = "arabic_ext"


def upgrade() -> None:
    conn = op.get_bind()

    # Recompute the FTS vector for any row that predates the trigger
    # (search_vector IS NULL).  Uses the exact weighted expression from
    # fn_books_update_search_vector() so backfilled rows rank identically.
    result = conn.execute(
        sa.text(
            f"""
            UPDATE books
            SET search_vector =
                setweight(to_tsvector('{_TS_CONFIG}', COALESCE(title,  '')), 'A') ||
                setweight(to_tsvector('{_TS_CONFIG}', COALESCE(author, '')), 'B') ||
                setweight(to_tsvector('{_TS_CONFIG}', COALESCE(tags,   '')), 'C')
            WHERE search_vector IS NULL
            """
        )
    )
    logger.info("[0041] Backfilled search_vector for %d pre-trigger row(s).", result.rowcount)


def downgrade() -> None:
    # Not reversible per-row: clearing pre-trigger search vectors would remove
    # legitimate FTS data.  A no-op downgrade keeps the chain consistent.
    logger.info("[0041] Backfill is not reversible — no-op downgrade.")
