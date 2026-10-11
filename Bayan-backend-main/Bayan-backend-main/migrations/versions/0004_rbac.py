"""Create RBAC tables: roles, permissions, role_permissions, user_roles.

BAYAN AUTH MIGRATION — Phase 3, Batch 3.C
──────────────────────────────────────────
Adds role-based access control infrastructure.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "permissions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "code", sa.String(100), unique=True, nullable=False, index=True, comment="e.g. 'book.upload', 'user.manage'"
        ),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(100), nullable=False, comment="Display name, e.g. 'Super Admin'"),
        sa.Column(
            "slug",
            sa.String(100),
            unique=True,
            nullable=False,
            index=True,
            comment="Unique code identifier, e.g. 'super_admin'",
        ),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("is_system_role", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission_id", sa.Integer(), sa.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
        if_not_exists=True,
    )

    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("user_roles")
    op.drop_table("role_permissions")
    op.drop_table("roles")
    op.drop_table("permissions")
