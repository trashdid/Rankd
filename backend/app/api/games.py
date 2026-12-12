from datetime import UTC, datetime
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.serializers import game_to_out, game_to_rules
from app.auth.dependencies import require_user
from app.config import Settings, get_settings
from app.db.models import Game, ScoreSubmission, Team, TeamMember, User
from app.db.session import get_db
from app.schemas.dto import (
    ContributingSubmissionOut,
    EloDayEventOut,
    EloIndividualEntryOut,
    EloLeaderboardOut,
    EloTeamEntryOut,
    GameConfig,
    GameOut,
    GameTemplateOut,
    IndividualEntryOut,
    LeaderboardOut,
    TeamEntryOut,
    TeamMemberBreakdownOut,
)
from app.scoring.domain import (
    EloDayEvent,
    EloTeamRanking,
    IndividualStrategyName,
    PlayerInfo,
    ScoreDirection,
    SubmissionRecord,
    TeamInfo,
    TeamMemberInfo,
    TeamStrategyName,
    Timeframe,
)
from app.scoring.elo import compute_elo_leaderboard
from app.scoring.engine import compute_leaderboard, compute_timeframe_bounds
from app.scoring.templates import GAME_TEMPLATES

router = APIRouter(tags=["games"])


@router.get("/game-templates", response_model=list[GameTemplateOut])
async def list_game_templates(
    _: User = Depends(require_user),
) -> list[GameTemplateOut]:
    return [
        GameTemplateOut(
            key=t.key,
            name=t.name,
            tagline=t.tagline,
            best_for=t.best_for,
            score_direction=cast(ScoreDirection, t.score_direction),
            individual_strategy=cast(IndividualStrategyName, t.individual_strategy),
            teams_enabled=t.teams_enabled,
            team_strategy=cast(TeamStrategyName, t.team_strategy),
            config=GameConfig.model_validate(t.config),
        )
        for t in GAME_TEMPLATES
    ]


@router.get("/games", response_model=list[GameOut])
async def list_games(
    include_inactive: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    viewer: User = Depends(require_user),
) -> list[GameOut]:
    stmt = select(Game).order_by(Game.created_at.asc(), Game.name.asc())
    if not (include_inactive and viewer.is_admin):
        stmt = stmt.where(Game.is_active.is_(True))
    res = await db.execute(stmt)
    return [game_to_out(g) for g in res.scalars().all()]


@router.get("/games/{slug}", response_model=GameOut)
async def get_game(
    slug: str,
    db: AsyncSession = Depends(get_db),
    viewer: User = Depends(require_user),
) -> GameOut:
    res = await db.execute(select(Game).where(Game.slug == slug))
    game = res.scalar_one_or_none()
    if game is None or (not game.is_active and not viewer.is_admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")
    return game_to_out(game)


async def _load_scoring_inputs(
    *,
    db: AsyncSession,
    game: Game,
    settings: Settings,
    bounds: tuple[datetime, datetime] | None,
) -> tuple[list[PlayerInfo], list[TeamInfo], list[TeamMemberInfo], list[SubmissionRecord]]:
    teams_res = await db.execute(
        select(Team)
        .where(Team.game_id == game.id)
        .options(selectinload(Team.members).selectinload(TeamMember.user))
    )
    teams_orm = list(teams_res.scalars().all())

    subs_stmt = (
        select(
            ScoreSubmission.id,
            ScoreSubmission.user_id,
            ScoreSubmission.team_id,
            ScoreSubmission.score,
            ScoreSubmission.weight,
            ScoreSubmission.played_at,
            ScoreSubmission.notes,
            ScoreSubmission.extra_data,
            User.username,
            User.display_name,
        )
        .join(User, ScoreSubmission.user_id == User.id)
        .where(
            ScoreSubmission.game_id == game.id,
            ScoreSubmission.status == "approved",
        )
    )
    if bounds is not None:
        start_utc, end_utc = bounds
        subs_stmt = subs_stmt.where(
            ScoreSubmission.played_at >= start_utc,
            ScoreSubmission.played_at < end_utc,
        )
    subs_stmt = subs_stmt.order_by(
        ScoreSubmission.played_at.desc(),
        ScoreSubmission.id.desc(),
    ).limit(settings.leaderboard_max_submissions)
    subs_res = await db.execute(subs_stmt)
    subs_rows = subs_res.all()

    team_infos: list[TeamInfo] = []
    member_infos: list[TeamMemberInfo] = []
    players_by_id: dict[object, PlayerInfo] = {}

    for t in teams_orm:
        team_infos.append(TeamInfo(team_id=t.id, name=t.name))
        for m in t.members:
            member_infos.append(
                TeamMemberInfo(
                    team_id=t.id,
                    user_id=m.user_id,
                    username=m.user.username,
                    display_name=m.user.display_name,
                    weight=m.weight,
                )
            )
            players_by_id[m.user_id] = PlayerInfo(
                user_id=m.user_id,
                username=m.user.username,
                display_name=m.user.display_name,
                team_id=t.id,
                team_name=t.name,
            )

    submission_records: list[SubmissionRecord] = []
    for s in subs_rows:
        if s.user_id not in players_by_id:
            players_by_id[s.user_id] = PlayerInfo(
                user_id=s.user_id,
                username=s.username,
                display_name=s.display_name,
                team_id=None,
                team_name=None,
            )
        submission_records.append(
            SubmissionRecord(
                submission_id=s.id,
                user_id=s.user_id,
                team_id=s.team_id,
                score=s.score,
                weight=s.weight,
                played_at=s.played_at,
                notes=s.notes,
                extra_data=dict(s.extra_data or {}),
            )
        )

    return list(players_by_id.values()), team_infos, member_infos, submission_records


@router.get("/games/{slug}/leaderboard", response_model=LeaderboardOut)
async def get_leaderboard(
    slug: str,
    timeframe: Timeframe = Query(default="day"),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    viewer: User = Depends(require_user),
) -> LeaderboardOut:
    game_res = await db.execute(select(Game).where(Game.slug == slug))
    game = game_res.scalar_one_or_none()
    if game is None or (not game.is_active and not viewer.is_admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")

    now = datetime.now(UTC)
    bounds = compute_timeframe_bounds(timeframe, tz_name=settings.app_timezone, now=now)
    players, team_infos, member_infos, submission_records = await _load_scoring_inputs(
        db=db,
        game=game,
        settings=settings,
        bounds=bounds,
    )

    rules = game_to_rules(game)
    result = compute_leaderboard(
        rules=rules,
        players=players,
        teams=team_infos,
        members=member_infos,
        submissions=submission_records,
        timeframe=timeframe,
        now=now,
        tz_name=settings.app_timezone,
    )

    def _serialize_team(tr: object) -> TeamEntryOut:
        from app.scoring.domain import TeamRanking

        assert isinstance(tr, TeamRanking)
        return TeamEntryOut(
            rank=tr.rank,
            team_id=tr.team_id,
            team_name=tr.team_name,
            score=tr.score,
            active_member_count=tr.active_member_count,
            total_member_count=tr.total_member_count,
            submission_count=tr.submission_count,
            members=[
                TeamMemberBreakdownOut(
                    user_id=m.user_id,
                    username=m.username,
                    display_name=m.display_name,
                    weight=m.weight,
                    effective_weight_share=m.effective_weight_share,
                    individual_score=m.individual_score,
                    weighted_contribution=m.weighted_contribution,
                    submission_count=m.submission_count,
                    is_active=m.is_active,
                )
                for m in tr.members
            ],
        )

    return LeaderboardOut(
        game=game_to_out(game),
        timeframe=timeframe,
        individuals=[
            IndividualEntryOut(
                rank=i.rank,
                user_id=i.user_id,
                username=i.username,
                display_name=i.display_name,
                team_id=i.team_id,
                team_name=i.team_name,
                score=i.score,
                submission_count=i.submission_count,
                submissions=[
                    ContributingSubmissionOut(
                        submission_id=sub.submission_id,
                        score=sub.score,
                        played_at=sub.played_at,
                        notes=sub.notes,
                        extra_data=dict(sub.extra_data),
                    )
                    for sub in i.submissions[: settings.leaderboard_max_inline_submissions]
                ],
            )
            for i in result.individuals
        ],
        teams=[_serialize_team(t) for t in result.teams],
        unranked_teams=[_serialize_team(t) for t in result.unranked_teams],
    )


def _serialize_elo_event(ev: EloDayEvent) -> EloDayEventOut:
    return EloDayEventOut(
        day=ev.day,
        daily_score=ev.daily_score,
        daily_rank=ev.daily_rank,
        participant_count=ev.participant_count,
        rating_before=ev.rating_before,
        rating_after=ev.rating_after,
        delta=ev.delta,
    )


def _serialize_elo_team(tr: EloTeamRanking) -> EloTeamEntryOut:
    return EloTeamEntryOut(
        rank=tr.rank,
        team_id=tr.team_id,
        team_name=tr.team_name,
        rating=tr.rating,
        delta=tr.delta,
        peak_rating=tr.peak_rating,
        rated_days=tr.rated_days,
        daily_wins=tr.daily_wins,
        history=[_serialize_elo_event(ev) for ev in tr.history],
    )


@router.get("/games/{slug}/elo", response_model=EloLeaderboardOut)
async def get_elo_leaderboard(
    slug: str,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    viewer: User = Depends(require_user),
) -> EloLeaderboardOut:
    game_res = await db.execute(select(Game).where(Game.slug == slug))
    game = game_res.scalar_one_or_none()
    if game is None or (not game.is_active and not viewer.is_admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")

    rules = game_to_rules(game)
    if not rules.elo_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Elo ratings are not enabled for this game.",
        )

    players, team_infos, member_infos, submission_records = await _load_scoring_inputs(
        db=db,
        game=game,
        settings=settings,
        bounds=None,
    )

    result = compute_elo_leaderboard(
        rules=rules,
        players=players,
        teams=team_infos,
        members=member_infos,
        submissions=submission_records,
        tz_name=settings.app_timezone,
        max_history=settings.leaderboard_max_inline_submissions,
    )

    return EloLeaderboardOut(
        game=game_to_out(game),
        initial_rating=result.initial_rating,
        k_factor=result.k_factor,
        total_rated_individual_days=result.total_rated_individual_days,
        total_rated_team_days=result.total_rated_team_days,
        individuals=[
            EloIndividualEntryOut(
                rank=i.rank,
                user_id=i.user_id,
                username=i.username,
                display_name=i.display_name,
                team_id=i.team_id,
                team_name=i.team_name,
                rating=i.rating,
                delta=i.delta,
                peak_rating=i.peak_rating,
                rated_days=i.rated_days,
                daily_wins=i.daily_wins,
                history=[_serialize_elo_event(ev) for ev in i.history],
            )
            for i in result.individuals
        ],
        teams=[_serialize_elo_team(t) for t in result.teams],
        unranked_teams=[_serialize_elo_team(t) for t in result.unranked_teams],
    )
