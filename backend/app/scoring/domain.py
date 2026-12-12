from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

ScoreDirection = Literal["DESC", "ASC"]
IndividualStrategyName = Literal["average", "best", "sum", "latest"]
TeamStrategyName = Literal[
    "weighted_average",
    "unweighted_average",
    "submission_weighted",
    "sum",
    "best",
]
TeamAttributionMode = Literal["current_roster", "submission_snapshot"]
Timeframe = Literal["day", "week", "month", "all"]

WEIGHTED_TEAM_STRATEGIES: frozenset[str] = frozenset({"weighted_average", "submission_weighted"})


def is_weighted_team_strategy(strategy: str) -> bool:
    return strategy in WEIGHTED_TEAM_STRATEGIES


@dataclass(frozen=True, slots=True)
class ScoringRules:
    score_direction: ScoreDirection = "DESC"
    individual_strategy: str = "average"
    teams_enabled: bool = True
    team_strategy: str = "unweighted_average"
    score_unit: str = "pts"
    decimals: int = 2
    min_submissions_per_player: int = 1
    min_active_members_per_team: int = 1
    exclude_inactive_members: bool = True
    team_attribution_mode: TeamAttributionMode = "current_roster"
    elo_enabled: bool = False
    elo_initial_rating: int = 1200
    elo_k_factor: int = 32


@dataclass(frozen=True, slots=True)
class PlayerInfo:
    user_id: UUID
    username: str
    display_name: str
    team_id: UUID | None = None
    team_name: str | None = None


@dataclass(frozen=True, slots=True)
class TeamInfo:
    team_id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class TeamMemberInfo:
    team_id: UUID
    user_id: UUID
    username: str
    display_name: str
    weight: Decimal = Decimal("1")


@dataclass(frozen=True, slots=True)
class SubmissionRecord:
    submission_id: UUID
    user_id: UUID
    team_id: UUID | None
    score: Decimal
    played_at: datetime
    weight: Decimal = Decimal("1")
    notes: str | None = None
    extra_data: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class IndividualRanking:
    rank: int
    user_id: UUID
    username: str
    display_name: str
    team_id: UUID | None
    team_name: str | None
    score: Decimal
    raw_score: Decimal
    submission_count: int
    submissions: tuple[SubmissionRecord, ...]


@dataclass(frozen=True, slots=True)
class TeamMemberBreakdown:
    user_id: UUID
    username: str
    display_name: str
    weight: Decimal
    effective_weight_share: Decimal
    individual_score: Decimal | None
    weighted_contribution: Decimal | None
    submission_count: int
    is_active: bool


@dataclass(frozen=True, slots=True)
class TeamRanking:
    rank: int | None
    team_id: UUID
    team_name: str
    score: Decimal | None
    raw_score: Decimal | None
    active_member_count: int
    total_member_count: int
    submission_count: int
    members: tuple[TeamMemberBreakdown, ...]


@dataclass(frozen=True, slots=True)
class LeaderboardResult:
    timeframe: Timeframe
    individuals: tuple[IndividualRanking, ...]
    teams: tuple[TeamRanking, ...]
    unranked_teams: tuple[TeamRanking, ...]


@dataclass(frozen=True, slots=True)
class EloDayEvent:
    day: date
    daily_score: Decimal
    daily_rank: int
    participant_count: int
    rating_before: Decimal
    rating_after: Decimal
    delta: Decimal
    raw_delta: Decimal


@dataclass(frozen=True, slots=True)
class EloIndividualRanking:
    rank: int
    user_id: UUID
    username: str
    display_name: str
    team_id: UUID | None
    team_name: str | None
    rating: Decimal
    raw_rating: Decimal
    delta: Decimal
    peak_rating: Decimal
    rated_days: int
    daily_wins: int
    history: tuple[EloDayEvent, ...]


@dataclass(frozen=True, slots=True)
class EloTeamRanking:
    rank: int | None
    team_id: UUID
    team_name: str
    rating: Decimal
    raw_rating: Decimal
    delta: Decimal
    peak_rating: Decimal
    rated_days: int
    daily_wins: int
    history: tuple[EloDayEvent, ...]


@dataclass(frozen=True, slots=True)
class EloLeaderboardResult:
    initial_rating: int
    k_factor: int
    total_rated_individual_days: int
    total_rated_team_days: int
    individuals: tuple[EloIndividualRanking, ...]
    teams: tuple[EloTeamRanking, ...]
    unranked_teams: tuple[EloTeamRanking, ...]
