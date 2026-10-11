"""Create notification_outbox table (legacy pre-applied table was missing).

notification_outbox stores delivery-intent records for Telegram notification
dispatch (dual-write from RedisStreamDispatcher + direct enqueue).

This table was documented as "pre-applied" in baseline revision 0001 but
was never actually created in the target database, causing
UndefinedTableError at runtime.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_outbox",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("book_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.Text(), server_default=""),
        sa.Column("author", sa.Text(), server_default=""),
        sa.Column("file_url", sa.Text(), nullable=True),
        sa.Column("legacy_file_id", sa.Text(), nullable=True),
        sa.Column("requested_lang", sa.Text(), server_default="ar"),
        sa.Column("found_lang", sa.Text(), server_default="ar"),
        sa.Column("status", sa.Text(), server_default="pending"),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0")),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.current_timestamp(),
            nullable=False,
        ),
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
        sa.Column(
            "tenant_id",
            sa.String(36),
            server_default="00000000000000000000000000000000",
        ),
        if_not_exists=True,
    )
    op.create_index(
        "ix_notification_outbox_status",
        "notification_outbox",
        ["status"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_notification_outbox_user_id",
        "notification_outbox",
        ["user_id"],
        if_not_exists=True,
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    if "notification_outbox" not in tables:
        return
    indexes = {i["name"] for i in inspector.get_indexes("notification_outbox")}
    if "ix_notification_outbox_user_id" in indexes:
        op.drop_index("ix_notification_outbox_user_id", table_name="notification_outbox")
    if "ix_notification_outbox_status" in indexes:
        op.drop_index("ix_notification_outbox_status", table_name="notification_outbox")
    op.drop_table("notification_outbox")
