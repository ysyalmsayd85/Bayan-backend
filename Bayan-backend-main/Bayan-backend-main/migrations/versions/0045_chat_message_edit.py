"""045: Add updated_at to chat_messages for edit/regenerate.

F6.2 / F6.3 — chat message editing and regeneration.
"""

import sqlalchemy as sa
from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    current_columns = {c["name"] for c in inspector.get_columns("chat_messages")}
    if "updated_at" in current_columns:
        return
    op.add_column(
        "chat_messages",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute("UPDATE chat_messages SET updated_at = created_at WHERE updated_at IS NULL")
    op.alter_column(
        "chat_messages",
        "updated_at",
        nullable=False,
        server_default=sa.text("now()"),
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    current_columns = {c["name"] for c in inspector.get_columns("chat_messages")}
    if "updated_at" not in current_columns:
        return
    op.drop_column("chat_messages", "updated_at")
