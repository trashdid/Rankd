"""Initial schema for Rankd multi-game leaderboard

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-10 19:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "games",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("template_key", sa.String(length=32), nullable=False, server_default="custom"),
        sa.Column("score_direction", sa.String(length=4), nullable=False, server_default="DESC"),
        sa.Column(
            "individual_strategy", sa.String(length=32), nullable=False, server_default="average"
        ),
        sa.Column("teams_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "team_strategy",
            sa.String(length=32),
            nullable=False,
            server_default="weighted_average",
        ),
        sa.Column(
            "config_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("slug ~ '^[a-z0-9-]+$'", name="ck_games_slug_format"),
        sa.CheckConstraint("score_direction IN ('DESC', 'ASC')", name="ck_games_score_direction"),
        sa.CheckConstraint(
            "individual_strategy IN ('average', 'best', 'sum', 'latest')",
            name="ck_games_individual_strategy",
        ),
        sa.CheckConstraint(
            "team_strategy IN "
            "('weighted_average', 'unweighted_average', 'submission_weighted', 'sum', 'best')",
            name="ck_games_team_strategy",
        ),
    )
    op.create_index("ix_games_slug", "games", ["slug"], unique=True)

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("authentik_sub", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_login_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_users_authentik_sub", "users", ["authentik_sub"], unique=True)

    op.create_table(
        "teams",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "game_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("games.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("game_id", "name", name="uq_teams_game_name"),
        sa.UniqueConstraint("id", "game_id", name="uq_teams_id_game"),
    )
    op.create_index("ix_teams_game_id", "teams", ["game_id"], unique=False)

    op.create_table(
        "team_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("game_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "weight",
            sa.Numeric(precision=10, scale=4),
            nullable=False,
            server_default=sa.text("1.0000"),
        ),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["team_id", "game_id"],
            ["teams.id", "teams.game_id"],
            ondelete="CASCADE",
            name="fk_team_members_team_game",
        ),
        sa.UniqueConstraint("game_id", "user_id", name="uq_team_members_one_team_per_game"),
        sa.CheckConstraint("weight > 0", name="ck_team_members_weight_positive"),
    )
    op.create_index("ix_team_members_team_id", "team_members", ["team_id"], unique=False)
    op.create_index("ix_team_members_game_id", "team_members", ["game_id"], unique=False)
    op.create_index("ix_team_members_user_id", "team_members", ["user_id"], unique=False)

    op.create_table(
        "score_submissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "game_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("games.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("teams.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("score", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column(
            "weight",
            sa.Numeric(precision=10, scale=4),
            nullable=False,
            server_default=sa.text("1.0000"),
        ),
        sa.Column(
            "extra_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="approved"),
        sa.Column(
            "played_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("weight > 0", name="ck_submissions_weight_positive"),
        sa.CheckConstraint(
            "status IN ('approved', 'pending', 'rejected')", name="ck_submissions_status"
        ),
    )
    op.create_index(
        "ix_submissions_game_status_played_at",
        "score_submissions",
        ["game_id", "status", sa.text("played_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_submissions_user_created_at",
        "score_submissions",
        ["user_id", sa.text("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_submissions_user_created_at", table_name="score_submissions")
    op.drop_index("ix_submissions_game_status_played_at", table_name="score_submissions")
    op.drop_table("score_submissions")
    op.drop_index("ix_team_members_user_id", table_name="team_members")
    op.drop_index("ix_team_members_game_id", table_name="team_members")
    op.drop_index("ix_team_members_team_id", table_name="team_members")
    op.drop_table("team_members")
    op.drop_index("ix_teams_game_id", table_name="teams")
    op.drop_table("teams")
    op.drop_index("ix_users_authentik_sub", table_name="users")
    op.drop_table("users")
    op.drop_index("ix_games_slug", table_name="games")
    op.drop_table("games")
