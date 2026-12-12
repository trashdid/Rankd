"""v0.3.0: default games.team_strategy to unweighted_average

Revision ID: 0003_v030_unweighted_default
Revises: 0002_security_hardening
Create Date: 2026-12-12 03:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_v030_unweighted_default"
down_revision: str | None = "0002_security_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "games",
        "team_strategy",
        existing_type=sa.String(length=32),
        existing_nullable=False,
        server_default=sa.text("'unweighted_average'"),
    )


def downgrade() -> None:
    op.alter_column(
        "games",
        "team_strategy",
        existing_type=sa.String(length=32),
        existing_nullable=False,
        server_default=sa.text("'weighted_average'"),
    )
