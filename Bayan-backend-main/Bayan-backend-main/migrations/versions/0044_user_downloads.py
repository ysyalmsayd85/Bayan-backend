"""Offline reading download registry (F4) — ``user_downloads`` table.

This migration adds a per-user offline download registry used by the
offline reading + sync protocol:

* Each row tracks one **(user, book, device)** offline package: its status
  (``active`` / ``removed``), the persisted object handle (``file_url``), an
  integrity hash (``book_hash``), and its size.
* ``downloaded_at`` / ``last_opened_at`` record lifecycle events.
* ``updated_at`` is the registry watermark: the sync endpoint returns rows
  changed after the client cursor so clients can add / remove local packages.

Notes
-----
- ``UNIQUE (user_id, book_id, device_id)`` lets the same user store the book
  on multiple devices while de-duplicating re-downloads on one device.
- ``user_accounts`` / ``books`` references cascade on delete.
- Every statement is wrapped in a savepoint so a failure on one step is
  logged and skipped rather than aborting the whole migration (mirrors 0043).
- ``downgrade()`` drops the table (and its indexes).
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator, Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0044")

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


@contextlib.contextmanager
def _safe_step(conn: sa.Connection, label: str) -> Iterator[None]:
    """Run a body inside a SAVEPOINT so a failure never aborts the transaction."""
    try:
        with conn.begin_nested():
            yield
    except Exception as exc:
        logger.warning("Migration 0044: step '%s' failed and was skipped — %s", label, exc)


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    if "user_downloads" not in tables:
        with _safe_step(conn, "create user_downloads"):
            op.create_table(
                "user_downloads",
                sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
                sa.Column(
                    "user_id",
                    sa.String(36),
                    sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column(
                    "book_id",
                    sa.Integer(),
                    sa.ForeignKey("books.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("device_id", sa.String(128), nullable=False),
                sa.Column("status", sa.String(16), nullable=False, server_default="active"),
                sa.Column("file_url", sa.Text(), nullable=False, server_default=""),
                sa.Column("book_hash", sa.Text(), nullable=False, server_default=""),
                sa.Column("file_size_bytes", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
                sa.Column(
                    "downloaded_at",
                    sa.DateTime(timezone=True),
                    nullable=False,
                    server_default=sa.func.now(),
                ),
                sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column(
                    "updated_at",
                    sa.DateTime(timezone=True),
                    nullable=False,
                    server_default=sa.func.now(),
                ),
                sa.UniqueConstraint("user_id", "book_id", "device_id", name="uq_user_downloads_user_book_device"),
            )
            logger.info("[0044] Created user_downloads table.")

    with _safe_step(conn, "index user_downloads.updated_at"):
        op.create_index("ix_user_downloads_user_id", "user_downloads", ["user_id"])
        op.create_index("ix_user_downloads_book_id", "user_downloads", ["book_id"])
        op.create_index("ix_user_downloads_updated_at", "user_downloads", ["updated_at"])
        logger.info("[0044] Indexed user_downloads.")


def downgrade() -> None:
    conn = op.get_bind()
    tables = set(sa.inspect(conn).get_table_names())

    if "user_downloads" in tables:
        with _safe_step(conn, "drop user_downloads indexes"):
            op.drop_index("ix_user_downloads_updated_at", table_name="user_downloads")
            op.drop_index("ix_user_downloads_book_id", table_name="user_downloads")
            op.drop_index("ix_user_downloads_user_id", table_name="user_downloads")
        with _safe_step(conn, "drop user_downloads"):
            op.drop_table("user_downloads")
