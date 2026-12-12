"""Security hardening: session_version, is_disabled, unique usernames, non-empty names

Revision ID: 0002_security_hardening
Revises: 0001_initial_schema
Create Date: 2026-12-11 01:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_security_hardening"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "session_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "is_disabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # Deduplicate any colliding usernames before adding the unique constraint.
    op.execute(
        sa.text(
            """
            WITH ranked AS (
                SELECT id, username,
                       ROW_NUMBER() OVER (
                           PARTITION BY username ORDER BY created_at ASC, id ASC
                       ) AS rn
                FROM users
            )
            UPDATE users u
            SET username = LEFT(r.username, 90) || '-' || LEFT(REPLACE(r.id::text, '-', ''), 8)
            FROM ranked r
            WHERE u.id = r.id AND r.rn > 1
            """
        )
    )
    op.create_unique_constraint("uq_users_username", "users", ["username"])

    op.create_check_constraint("ck_games_name_nonempty", "games", "btrim(name) <> ''")
    op.create_check_constraint("ck_teams_name_nonempty", "teams", "btrim(name) <> ''")


def downgrade() -> None:
    op.drop_constraint("ck_teams_name_nonempty", "teams", type_="check")
    op.drop_constraint("ck_games_name_nonempty", "games", type_="check")
    op.drop_constraint("uq_users_username", "users", type_="unique")
    op.drop_column("users", "is_disabled")
    op.drop_column("users", "session_version")
