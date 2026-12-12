import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (
        CheckConstraint("slug ~ '^[a-z0-9-]+$'", name="ck_games_slug_format"),
        CheckConstraint("score_direction IN ('DESC', 'ASC')", name="ck_games_score_direction"),
        CheckConstraint(
            "individual_strategy IN ('average', 'best', 'sum', 'latest')",
            name="ck_games_individual_strategy",
        ),
        CheckConstraint("btrim(name) <> ''", name="ck_games_name_nonempty"),
        CheckConstraint(
            "team_strategy IN "
            "('weighted_average', 'unweighted_average', 'submission_weighted', 'sum', 'best')",
            name="ck_games_team_strategy",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    template_key: Mapped[str] = mapped_column(String(32), nullable=False, default="custom")
    score_direction: Mapped[str] = mapped_column(String(4), nullable=False, default="DESC")
    individual_strategy: Mapped[str] = mapped_column(String(32), nullable=False, default="average")
    teams_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    team_strategy: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unweighted_average",
        server_default=text("'unweighted_average'"),
    )
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    teams: Mapped[list[Team]] = relationship(
        back_populates="game", cascade="all, delete-orphan", passive_deletes=True
    )
    submissions: Mapped[list[ScoreSubmission]] = relationship(
        back_populates="game", cascade="all, delete-orphan", passive_deletes=True
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username", name="uq_users_username"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    authentik_sub: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    session_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    is_disabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_login_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    memberships: Mapped[list[TeamMember]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    submissions: Mapped[list[ScoreSubmission]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("game_id", "name", name="uq_teams_game_name"),
        UniqueConstraint("id", "game_id", name="uq_teams_id_game"),
        CheckConstraint("btrim(name) <> ''", name="ck_teams_name_nonempty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    game_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("games.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    game: Mapped[Game] = relationship(back_populates="teams")
    members: Mapped[list[TeamMember]] = relationship(
        back_populates="team",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="[TeamMember.team_id, TeamMember.game_id]",
        primaryjoin="and_(Team.id == TeamMember.team_id, Team.game_id == TeamMember.game_id)",
    )


class TeamMember(Base):
    __tablename__ = "team_members"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "game_id"],
            ["teams.id", "teams.game_id"],
            ondelete="CASCADE",
            name="fk_team_members_team_game",
        ),
        UniqueConstraint("game_id", "user_id", name="uq_team_members_one_team_per_game"),
        CheckConstraint("weight > 0", name="ck_team_members_weight_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    game_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("1.0000")
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    team: Mapped[Team] = relationship(
        back_populates="members",
        foreign_keys=[team_id, game_id],
        primaryjoin="and_(Team.id == TeamMember.team_id, Team.game_id == TeamMember.game_id)",
    )
    user: Mapped[User] = relationship(back_populates="memberships")


class ScoreSubmission(Base):
    __tablename__ = "score_submissions"
    __table_args__ = (
        CheckConstraint("weight > 0", name="ck_submissions_weight_positive"),
        CheckConstraint(
            "status IN ('approved', 'pending', 'rejected')", name="ck_submissions_status"
        ),
        Index(
            "ix_submissions_game_status_played_at",
            "game_id",
            "status",
            "played_at",
        ),
        Index(
            "ix_submissions_user_created_at",
            "user_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    game_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("games.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    score: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("1.0000")
    )
    extra_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="approved")
    played_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    game: Mapped[Game] = relationship(back_populates="submissions")
    user: Mapped[User] = relationship(back_populates="submissions")
    team: Mapped[Team | None] = relationship()
