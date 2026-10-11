"""Create admins table.

Legacy table was previously created out-of-band via schema.sql but was
never tracked by Alembic.  This migration brings it under Alembic management.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "admins",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.Text(), nullable=True),
        sa.Column("full_name", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False, server_default="sub_admin"),
        sa.Column("permissions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("added_by", sa.BigInteger(), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("pin_hash", sa.Text(), nullable=True),
        sa.Column("pin_salt", sa.Text(), nullable=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, server_default="00000000000000000000000000000000"),
        sa.PrimaryKeyConstraint("user_id"),
        if_not_exists=True,
    )

    inspector = inspect(op.get_bind())
    check_names = {ck["name"] for ck in inspector.get_check_constraints("admins")}
    fk_names = {fk["name"] for fk in inspector.get_foreign_keys("admins")}

    if "ck_admins_role" not in check_names:
        op.execute("ALTER TABLE admins ADD CONSTRAINT ck_admins_role CHECK (role IN ('super_admin', 'sub_admin'))")

    if "fk_admins_added_by" not in fk_names:
        op.execute(
            "ALTER TABLE admins ADD CONSTRAINT fk_admins_added_by "
            "FOREIGN KEY (added_by) REFERENCES admins (user_id) ON DELETE SET NULL"
        )

    op.execute("CREATE INDEX IF NOT EXISTS idx_admins_active_added_at ON admins (added_at ASC) WHERE is_active = TRUE")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_admins_active_added_at")
    op.execute("ALTER TABLE admins DROP CONSTRAINT IF EXISTS fk_admins_added_by")
    op.execute("ALTER TABLE admins DROP CONSTRAINT IF EXISTS ck_admins_role")
    op.drop_table("admins")
