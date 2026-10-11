"""Baseline — initial Alembic revision.

BAYAN AUTH MIGRATION — Phase 3
───────────────────────────────
This revision bootstraps the core domain tables on a fresh database.

In the original design the core domain tables (books, categories,
book_requests, ...) were assumed to be "pre-applied" out-of-band, and the
baseline was left empty. That breaks bootstrapping a brand-new database
because subsequent revisions (e.g. 0027) reference the ``books`` table that
no migration ever created.

This revision creates the core tables from the ORM models via
``Base.metadata.create_all``, scoped to exactly the pre-applied table set.
The auth/RBAC/reader/etc. tables are created by their own later revisions
(which are already idempotent), so they are deliberately left out here to
avoid duplicate table/index creation.

``authors`` is included in the bootstrap list because the ORM ``books`` table
declares ``ForeignKey("authors.id")`` (0043 normally creates it much later);
without it a fresh-DB ``alembic upgrade head`` fails at the baseline. 0043
already guards creation with ``if "authors" not in tables``, so it skips.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from infrastructure.database.models import Base

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Bootstrap the core domain tables so a fresh database can be migrated."""
    # env.py imports every model module onto ``Base.metadata`` before running
    # migrations, so the core tables are available here. ``op.get_bind()`` is
    # the sync Connection proxy Alembic passes through for async environments.
    bind = op.get_bind()
    # The ORM ``authors`` table carries ``ix_authors_name_trgm`` (GIN via
    # ``gin_trgm_ops``), which Postgres resolves from the ``pg_trgm``
    # extension. Install it first so a fresh-DB ``create`` succeeds; 0033
    # also installs it (idempotent) before its legacy trigram indexes.
    bind.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    bind.execute(sa.text("CREATE EXTENSION IF NOT EXISTS unaccent"))
    for name in (
        "tenants",  # FK dependency of user_accounts (and many later tables)
        "categories",
        "authors",
        "user_accounts",  # FK dependency of book_requests
        "books",
        "book_requests",
    ):
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    """Cannot revert the baseline."""
    pass
