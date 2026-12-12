from datetime import UTC, datetime, timedelta
from typing import Literal, cast

from app.db.models import Game, ScoreSubmission, Team, User
from app.schemas.dto import (
    GameConfig,
    GameOut,
    SubmissionOut,
    TeamMemberOut,
    TeamOut,
)
from app.scoring.domain import (
    IndividualStrategyName,
    ScoreDirection,
    ScoringRules,
    TeamStrategyName,
)


def parse_game_config(game: Game) -> GameConfig:
    return GameConfig.model_validate(game.config_json or {})


def game_to_rules(game: Game) -> ScoringRules:
    cfg = parse_game_config(game)
    return ScoringRules(
        score_direction=cast(ScoreDirection, game.score_direction),
        individual_strategy=game.individual_strategy,
        teams_enabled=game.teams_enabled,
        team_strategy=game.team_strategy,
        score_unit=cfg.score_unit,
        decimals=cfg.decimals,
        min_submissions_per_player=cfg.min_submissions_per_player,
        min_active_members_per_team=cfg.min_active_members_per_team,
        exclude_inactive_members=cfg.exclude_inactive_members,
        team_attribution_mode=cfg.team_attribution_mode,
        elo_enabled=cfg.elo_enabled,
        elo_initial_rating=cfg.elo_initial_rating,
        elo_k_factor=cfg.elo_k_factor,
    )


def game_to_out(game: Game) -> GameOut:
    return GameOut(
        id=game.id,
        slug=game.slug,
        name=game.name,
        description=game.description,
        template_key=game.template_key,
        score_direction=cast(ScoreDirection, game.score_direction),
        individual_strategy=cast(IndividualStrategyName, game.individual_strategy),
        teams_enabled=game.teams_enabled,
        team_strategy=cast(TeamStrategyName, game.team_strategy),
        config=parse_game_config(game),
        is_active=game.is_active,
        created_at=game.created_at,
        updated_at=game.updated_at,
    )


def team_to_out(team: Team) -> TeamOut:
    members = sorted(
        team.members,
        key=lambda m: (m.user.display_name.lower(), str(m.user_id)),
    )
    return TeamOut(
        id=team.id,
        game_id=team.game_id,
        name=team.name,
        created_at=team.created_at,
        members=[
            TeamMemberOut(
                id=m.id,
                team_id=m.team_id,
                game_id=m.game_id,
                user_id=m.user_id,
                username=m.user.username,
                display_name=m.user.display_name,
                weight=m.weight,
                joined_at=m.joined_at,
            )
            for m in members
        ],
    )


def compute_edit_window(
    submission: ScoreSubmission,
    game_config: GameConfig,
    viewer: User | None,
    now: datetime | None = None,
) -> tuple[bool, datetime | None]:
    ref = now or datetime.now(UTC)
    expires_at = (
        submission.created_at + timedelta(hours=game_config.edit_window_hours)
        if game_config.edit_window_hours > 0
        else None
    )
    if viewer is None:
        return False, expires_at
    if viewer.is_admin:
        return True, expires_at
    if viewer.id != submission.user_id:
        return False, expires_at
    if not submission.game.is_active:
        return False, expires_at
    if game_config.edit_window_hours <= 0:
        return False, None
    assert expires_at is not None
    return ref <= expires_at, expires_at


def submission_to_out(
    submission: ScoreSubmission,
    viewer: User | None = None,
    now: datetime | None = None,
) -> SubmissionOut:
    cfg = parse_game_config(submission.game)
    can_edit, expires_at = compute_edit_window(submission, cfg, viewer, now=now)
    return SubmissionOut(
        id=submission.id,
        game_id=submission.game_id,
        game_slug=submission.game.slug,
        game_name=submission.game.name,
        score_unit=cfg.score_unit,
        decimals=cfg.decimals,
        user_id=submission.user_id,
        username=submission.user.username,
        display_name=submission.user.display_name,
        team_id=submission.team_id,
        team_name=submission.team.name if submission.team is not None else None,
        score=submission.score,
        weight=submission.weight,
        extra_data=submission.extra_data or {},
        notes=submission.notes,
        status=cast(Literal["approved", "pending", "rejected"], submission.status),
        played_at=submission.played_at,
        created_at=submission.created_at,
        updated_at=submission.updated_at,
        can_edit=can_edit,
        edit_window_expires_at=expires_at,
    )
