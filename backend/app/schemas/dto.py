from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.scoring.domain import (
    IndividualStrategyName,
    ScoreDirection,
    TeamAttributionMode,
    TeamStrategyName,
    Timeframe,
)

MIN_SCORE_BOUND = Decimal("-9999999999.9999")
MAX_SCORE_BOUND = Decimal("9999999999.9999")
MIN_WEIGHT_BOUND = Decimal("0.0001")
MAX_WEIGHT_BOUND = Decimal("999999.0000")


def _validate_score_decimal(v: Decimal) -> Decimal:
    if not v.is_finite():
        raise ValueError("Score must be a finite number")
    if v < MIN_SCORE_BOUND or v > MAX_SCORE_BOUND:
        raise ValueError(f"Score must be between {MIN_SCORE_BOUND} and {MAX_SCORE_BOUND}")
    exponent = v.normalize().as_tuple().exponent
    if isinstance(exponent, int) and exponent < -4:
        raise ValueError("Score may have at most 4 decimal places")
    return v


def _validate_weight_decimal(v: Decimal) -> Decimal:
    if not v.is_finite():
        raise ValueError("Weight must be a finite number")
    if v < MIN_WEIGHT_BOUND or v > MAX_WEIGHT_BOUND:
        raise ValueError(f"Weight must be between {MIN_WEIGHT_BOUND} and {MAX_WEIGHT_BOUND}")
    exponent = v.normalize().as_tuple().exponent
    if isinstance(exponent, int) and exponent < -4:
        raise ValueError("Weight may have at most 4 decimal places")
    return v


class CustomFieldDef(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    key: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    label: str = Field(min_length=1, max_length=60)
    field_type: Literal["text", "number", "select"] = "text"
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("options")
    @classmethod
    def validate_options(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            opt = item.strip()
            if not (1 <= len(opt) <= 100):
                raise ValueError("Each option must be between 1 and 100 characters")
            cleaned.append(opt)
        return cleaned


class GameConfig(BaseModel):
    score_unit: str = Field(default="pts", max_length=24)
    decimals: int = Field(default=2, ge=0, le=4)
    min_score: Decimal | None = None
    max_score: Decimal | None = None
    min_submissions_per_player: int = Field(default=1, ge=1, le=1000)
    min_active_members_per_team: int = Field(default=1, ge=1, le=100)
    exclude_inactive_members: bool = True
    team_attribution_mode: TeamAttributionMode = "current_roster"
    edit_window_hours: int = Field(default=24, ge=0, le=720)
    auto_approve: bool = True
    require_notes: bool = False
    max_submissions_per_day: int | None = Field(default=None, ge=1, le=100)
    elo_enabled: bool = False
    elo_initial_rating: int = Field(default=1200, ge=100, le=5000)
    elo_k_factor: int = Field(default=32, ge=4, le=128)
    custom_fields: list[CustomFieldDef] = Field(default_factory=list, max_length=20)

    @field_validator("min_score", "max_score")
    @classmethod
    def validate_score_limits(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return _validate_score_decimal(v)

    @model_validator(mode="after")
    def validate_bounds(self) -> GameConfig:
        if (
            self.min_score is not None
            and self.max_score is not None
            and self.min_score > self.max_score
        ):
            raise ValueError("min_score cannot exceed max_score")
        return self


class GameTemplateOut(BaseModel):
    key: str
    name: str
    tagline: str
    best_for: str
    score_direction: ScoreDirection
    individual_strategy: IndividualStrategyName
    teams_enabled: bool
    team_strategy: TeamStrategyName
    config: GameConfig


class GameCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    template_key: str = Field(default="custom", max_length=32)
    score_direction: ScoreDirection = "DESC"
    individual_strategy: IndividualStrategyName = "average"
    teams_enabled: bool = True
    team_strategy: TeamStrategyName = "unweighted_average"
    config: GameConfig = Field(default_factory=GameConfig)
    is_active: bool = True


class GameUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    slug: str | None = Field(default=None, min_length=2, max_length=64, pattern=r"^[a-z0-9-]+$")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    template_key: str | None = Field(default=None, max_length=32)
    score_direction: ScoreDirection | None = None
    individual_strategy: IndividualStrategyName | None = None
    teams_enabled: bool | None = None
    team_strategy: TeamStrategyName | None = None
    config: GameConfig | None = None
    is_active: bool | None = None


class GameOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    name: str
    description: str
    template_key: str
    score_direction: ScoreDirection
    individual_strategy: IndividualStrategyName
    teams_enabled: bool
    team_strategy: TeamStrategyName
    config: GameConfig
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    email: str
    is_admin: bool
    is_disabled: bool = False


class AdminUserUpdate(BaseModel):
    is_disabled: bool | None = None
    is_admin: bool | None = None
    revoke_sessions: bool = False


class DevPersonaOut(BaseModel):
    id: UUID
    username: str
    display_name: str
    is_admin: bool


class DevSwitchRequest(BaseModel):
    user_id: UUID


class TeamCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)


class TeamUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)


class TeamMemberAssign(BaseModel):
    user_id: UUID
    weight: Decimal | None = Field(default=None)

    @field_validator("weight")
    @classmethod
    def validate_weight(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return _validate_weight_decimal(v)

    @property
    def effective_weight(self) -> Decimal:
        return Decimal("1.0000") if self.weight is None else self.weight


class TeamMemberWeightUpdate(BaseModel):
    weight: Decimal

    @field_validator("weight")
    @classmethod
    def validate_weight(cls, v: Decimal) -> Decimal:
        return _validate_weight_decimal(v)


class TeamMemberOut(BaseModel):
    id: UUID
    team_id: UUID
    game_id: UUID
    user_id: UUID
    username: str
    display_name: str
    weight: Decimal
    joined_at: datetime


class TeamOut(BaseModel):
    id: UUID
    game_id: UUID
    name: str
    created_at: datetime
    members: list[TeamMemberOut] = Field(default_factory=list)


class SubmissionCreate(BaseModel):
    game_id: UUID
    score: Decimal
    notes: str | None = Field(default=None, max_length=1000)
    extra_data: dict[str, Any] = Field(default_factory=dict)
    played_at: datetime | None = None

    @field_validator("score")
    @classmethod
    def validate_score_finite(cls, v: Decimal) -> Decimal:
        return _validate_score_decimal(v)


class SubmissionUpdate(BaseModel):
    score: Decimal | None = None
    notes: str | None = Field(default=None, max_length=1000)
    extra_data: dict[str, Any] | None = None
    played_at: datetime | None = None

    @field_validator("score")
    @classmethod
    def validate_score_finite(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return _validate_score_decimal(v)


class AdminSubmissionUpdate(SubmissionUpdate):
    status: Literal["approved", "pending", "rejected"] | None = None
    weight: Decimal | None = Field(default=None)

    @field_validator("weight")
    @classmethod
    def validate_weight(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return _validate_weight_decimal(v)


class SubmissionOut(BaseModel):
    id: UUID
    game_id: UUID
    game_slug: str
    game_name: str
    score_unit: str
    decimals: int
    user_id: UUID
    username: str
    display_name: str
    team_id: UUID | None
    team_name: str | None
    score: Decimal
    weight: Decimal
    extra_data: dict[str, Any]
    notes: str | None
    status: Literal["approved", "pending", "rejected"]
    played_at: datetime
    created_at: datetime
    updated_at: datetime
    can_edit: bool
    edit_window_expires_at: datetime | None


class ContributingSubmissionOut(BaseModel):
    submission_id: UUID
    score: Decimal
    played_at: datetime
    notes: str | None
    extra_data: dict[str, Any]


class IndividualEntryOut(BaseModel):
    rank: int
    user_id: UUID
    username: str
    display_name: str
    team_id: UUID | None
    team_name: str | None
    score: Decimal
    submission_count: int
    submissions: list[ContributingSubmissionOut]


class TeamMemberBreakdownOut(BaseModel):
    user_id: UUID
    username: str
    display_name: str
    weight: Decimal
    effective_weight_share: Decimal
    individual_score: Decimal | None
    weighted_contribution: Decimal | None
    submission_count: int
    is_active: bool


class TeamEntryOut(BaseModel):
    rank: int | None
    team_id: UUID
    team_name: str
    score: Decimal | None
    active_member_count: int
    total_member_count: int
    submission_count: int
    members: list[TeamMemberBreakdownOut]


class LeaderboardOut(BaseModel):
    game: GameOut
    timeframe: Timeframe
    individuals: list[IndividualEntryOut]
    teams: list[TeamEntryOut]
    unranked_teams: list[TeamEntryOut]


class EloDayEventOut(BaseModel):
    day: date
    daily_score: Decimal
    daily_rank: int
    participant_count: int
    rating_before: Decimal
    rating_after: Decimal
    delta: Decimal


class EloIndividualEntryOut(BaseModel):
    rank: int
    user_id: UUID
    username: str
    display_name: str
    team_id: UUID | None
    team_name: str | None
    rating: Decimal
    delta: Decimal
    peak_rating: Decimal
    rated_days: int
    daily_wins: int
    history: list[EloDayEventOut]


class EloTeamEntryOut(BaseModel):
    rank: int | None
    team_id: UUID
    team_name: str
    rating: Decimal
    delta: Decimal
    peak_rating: Decimal
    rated_days: int
    daily_wins: int
    history: list[EloDayEventOut]


class EloLeaderboardOut(BaseModel):
    game: GameOut
    initial_rating: int
    k_factor: int
    total_rated_individual_days: int
    total_rated_team_days: int
    individuals: list[EloIndividualEntryOut]
    teams: list[EloTeamEntryOut]
    unranked_teams: list[EloTeamEntryOut]


class HealthOut(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]
    migration_head: str
    dev_auth_bypass: bool
