"""Generalize users.authentik_sub column to users.oidc_sub

Revision ID: 0004_generalize_oidc_sub
Revises: 0003_v030_unweighted_default
Create Date: 2026-12-12 03:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_generalize_oidc_sub"
down_revision: str | None = "0003_v030_unweighted_default"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "authentik_sub",
        new_column_name="oidc_sub",
        existing_type=sa.String(length=255),
        existing_nullable=False,
    )
    op.execute("ALTER INDEX ix_users_authentik_sub RENAME TO ix_users_oidc_sub")


def downgrade() -> None:
    op.execute("ALTER INDEX ix_users_oidc_sub RENAME TO ix_users_authentik_sub")
    op.alter_column(
        "users",
        "oidc_sub",
        new_column_name="authentik_sub",
        existing_type=sa.String(length=255),
        existing_nullable=False,
    )
