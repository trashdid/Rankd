import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.serializers import (
    game_to_out,
    parse_game_config,
    submission_to_out,
    team_to_out,
)
from app.api.submissions import validate_submission_against_game
from app.auth.dependencies import require_admin
from app.config import Settings, get_settings
from app.db.models import Game, ScoreSubmission, Team, TeamMember, User
from app.db.session import get_db
from app.schemas.dto import (
    AdminSubmissionUpdate,
    AdminUserUpdate,
    GameCreate,
    GameOut,
    GameUpdate,
    SubmissionOut,
    TeamCreate,
    TeamMemberAssign,
    TeamMemberOut,
    TeamMemberWeightUpdate,
    TeamOut,
    TeamUpdate,
    UserOut,
)
from app.scoring.domain import is_weighted_team_strategy

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


@router.get("/users", response_model=list[UserOut])
async def admin_list_users(db: AsyncSession = Depends(get_db)) -> list[UserOut]:
    res = await db.execute(select(User).order_by(User.display_name.asc(), User.username.asc()))
    return [UserOut.model_validate(u) for u in res.scalars().all()]


@router.patch("/users/{user_id}", response_model=UserOut)
async def admin_update_user(
    user_id: UUID,
    payload: AdminUserUpdate,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    admin: User = Depends(require_admin),
) -> UserOut:
    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload.is_admin is not None and not settings.dev_auth_bypass:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Administrator privileges are managed by your identity provider group membership "
                f"('{settings.auth_admin_group}')."
            ),
        )

    if user.id == admin.id and (payload.is_disabled is True or payload.is_admin is False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot disable or demote your own administrator account.",
        )

    bump_session = payload.revoke_sessions
    if payload.is_disabled is not None and payload.is_disabled != user.is_disabled:
        user.is_disabled = payload.is_disabled
        if user.is_disabled:
            bump_session = True
    if payload.is_admin is not None and payload.is_admin != user.is_admin:
        user.is_admin = payload.is_admin
        bump_session = True
    if bump_session:
        user.session_version += 1

    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/games", response_model=list[GameOut])
async def admin_list_games(db: AsyncSession = Depends(get_db)) -> list[GameOut]:
    res = await db.execute(select(Game).order_by(Game.created_at.asc(), Game.name.asc()))
    return [game_to_out(g) for g in res.scalars().all()]


@router.post("/games", response_model=GameOut, status_code=status.HTTP_201_CREATED)
async def admin_create_game(
    payload: GameCreate,
    db: AsyncSession = Depends(get_db),
) -> GameOut:
    game = Game(
        slug=payload.slug,
        name=payload.name,
        description=payload.description,
        template_key=payload.template_key,
        score_direction=payload.score_direction,
        individual_strategy=payload.individual_strategy,
        teams_enabled=payload.teams_enabled,
        team_strategy=payload.team_strategy,
        config_json=payload.config.model_dump(mode="json"),
        is_active=payload.is_active,
    )
    db.add(game)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A game with slug '{payload.slug}' already exists.",
        ) from exc
    await db.refresh(game)
    return game_to_out(game)


@router.patch("/games/{game_id}", response_model=GameOut)
async def admin_update_game(
    game_id: UUID,
    payload: GameUpdate,
    db: AsyncSession = Depends(get_db),
) -> GameOut:
    res = await db.execute(select(Game).where(Game.id == game_id))
    game = res.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")

    if payload.slug is not None:
        game.slug = payload.slug
    if payload.name is not None:
        game.name = payload.name
    if payload.description is not None:
        game.description = payload.description
    if payload.template_key is not None:
        game.template_key = payload.template_key
    if payload.score_direction is not None:
        game.score_direction = payload.score_direction
    if payload.individual_strategy is not None:
        game.individual_strategy = payload.individual_strategy
    if payload.teams_enabled is not None:
        game.teams_enabled = payload.teams_enabled
    if payload.team_strategy is not None:
        game.team_strategy = payload.team_strategy
    if payload.config is not None:
        game.config_json = payload.config.model_dump(mode="json")
    if payload.is_active is not None:
        game.is_active = payload.is_active
    game.updated_at = datetime.now(UTC)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A game with slug '{payload.slug}' already exists.",
        ) from exc
    await db.refresh(game)
    return game_to_out(game)


@router.delete("/games/{game_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete_game(
    game_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    res = await db.execute(select(Game).where(Game.id == game_id))
    game = res.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")
    await db.delete(game)
    await db.commit()


@router.get("/games/{game_id}/teams", response_model=list[TeamOut])
async def admin_list_teams(
    game_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[TeamOut]:
    res = await db.execute(
        select(Team)
        .where(Team.game_id == game_id)
        .options(selectinload(Team.members).selectinload(TeamMember.user))
        .order_by(Team.name.asc())
    )
    return [team_to_out(t) for t in res.scalars().all()]


@router.post("/games/{game_id}/teams", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
async def admin_create_team(
    game_id: UUID,
    payload: TeamCreate,
    db: AsyncSession = Depends(get_db),
) -> TeamOut:
    game_res = await db.execute(select(Game).where(Game.id == game_id))
    game = game_res.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found.")

    team = Team(game_id=game_id, name=payload.name.strip())
    db.add(team)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A team named '{payload.name}' already exists in this game.",
        ) from exc

    loaded_res = await db.execute(
        select(Team)
        .where(Team.id == team.id)
        .options(selectinload(Team.members).selectinload(TeamMember.user))
    )
    return team_to_out(loaded_res.scalar_one())


@router.patch("/teams/{team_id}", response_model=TeamOut)
async def admin_update_team(
    team_id: UUID,
    payload: TeamUpdate,
    db: AsyncSession = Depends(get_db),
) -> TeamOut:
    res = await db.execute(
        select(Team)
        .where(Team.id == team_id)
        .options(selectinload(Team.members).selectinload(TeamMember.user))
    )
    team = res.scalar_one_or_none()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")
    team.name = payload.name.strip()
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A team named '{payload.name}' already exists in this game.",
        ) from exc
    await db.refresh(team)
    return team_to_out(team)


@router.delete("/teams/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete_team(
    team_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    res = await db.execute(select(Team).where(Team.id == team_id))
    team = res.scalar_one_or_none()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")
    await db.delete(team)
    await db.commit()


@router.put("/teams/{team_id}/members", response_model=TeamMemberOut)
async def admin_assign_team_member(
    team_id: UUID,
    payload: TeamMemberAssign,
    db: AsyncSession = Depends(get_db),
) -> TeamMemberOut:
    team_res = await db.execute(
        select(Team).where(Team.id == team_id).options(selectinload(Team.game))
    )
    team = team_res.scalar_one_or_none()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    effective_weight = payload.effective_weight
    if not is_weighted_team_strategy(team.game.team_strategy) and effective_weight != Decimal("1"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Custom member weights are only allowed when weighted team scoring is enabled.",
        )

    user_res = await db.execute(select(User).where(User.id == payload.user_id))
    user = user_res.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    stmt = (
        pg_insert(TeamMember)
        .values(
            id=uuid.uuid4(),
            team_id=team.id,
            game_id=team.game_id,
            user_id=payload.user_id,
            weight=effective_weight,
            joined_at=datetime.now(UTC),
        )
        .on_conflict_do_update(
            constraint="uq_team_members_one_team_per_game",
            set_={
                "team_id": team.id,
                "weight": effective_weight,
            },
        )
        .returning(TeamMember)
    )
    member_res = await db.execute(stmt)
    member = member_res.scalar_one()
    await db.commit()
    return TeamMemberOut(
        id=member.id,
        team_id=member.team_id,
        game_id=member.game_id,
        user_id=member.user_id,
        username=user.username,
        display_name=user.display_name,
        weight=member.weight,
        joined_at=member.joined_at,
    )


@router.patch("/team-members/{member_id}", response_model=TeamMemberOut)
async def admin_update_member_weight(
    member_id: UUID,
    payload: TeamMemberWeightUpdate,
    db: AsyncSession = Depends(get_db),
) -> TeamMemberOut:
    res = await db.execute(
        select(TeamMember)
        .where(TeamMember.id == member_id)
        .options(
            selectinload(TeamMember.user),
            selectinload(TeamMember.team).selectinload(Team.game),
        )
    )
    member = res.scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member not found.")
    if not is_weighted_team_strategy(member.team.game.team_strategy) and payload.weight != Decimal(
        "1"
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Custom member weights are only allowed when weighted team scoring is enabled.",
        )
    member.weight = payload.weight
    await db.commit()
    await db.refresh(member)
    return TeamMemberOut(
        id=member.id,
        team_id=member.team_id,
        game_id=member.game_id,
        user_id=member.user_id,
        username=member.user.username,
        display_name=member.user.display_name,
        weight=member.weight,
        joined_at=member.joined_at,
    )


@router.delete("/team-members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_remove_team_member(
    member_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    res = await db.execute(select(TeamMember).where(TeamMember.id == member_id))
    member = res.scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member not found.")
    await db.delete(member)
    await db.commit()


@router.get("/submissions", response_model=list[SubmissionOut])
async def admin_list_submissions(
    game_id: UUID | None = Query(default=None),
    user_id: UUID | None = Query(default=None),
    submission_status: Literal["approved", "pending", "rejected"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> list[SubmissionOut]:
    stmt = (
        select(ScoreSubmission)
        .options(
            selectinload(ScoreSubmission.game),
            selectinload(ScoreSubmission.user),
            selectinload(ScoreSubmission.team),
        )
        .order_by(ScoreSubmission.created_at.desc())
        .limit(limit)
    )
    if game_id is not None:
        stmt = stmt.where(ScoreSubmission.game_id == game_id)
    if user_id is not None:
        stmt = stmt.where(ScoreSubmission.user_id == user_id)
    if submission_status is not None:
        stmt = stmt.where(ScoreSubmission.status == submission_status)
    res = await db.execute(stmt)
    return [submission_to_out(s, viewer=admin) for s in res.scalars().all()]


@router.patch("/submissions/{submission_id}", response_model=SubmissionOut)
async def admin_update_submission(
    submission_id: UUID,
    payload: AdminSubmissionUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> SubmissionOut:
    res = await db.execute(
        select(ScoreSubmission)
        .where(ScoreSubmission.id == submission_id)
        .options(
            selectinload(ScoreSubmission.game),
            selectinload(ScoreSubmission.user),
            selectinload(ScoreSubmission.team),
        )
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")

    cfg = parse_game_config(sub.game)
    new_score = payload.score if payload.score is not None else sub.score
    new_notes = payload.notes if "notes" in payload.model_fields_set else sub.notes
    new_extra = payload.extra_data if payload.extra_data is not None else (sub.extra_data or {})
    new_played_at = payload.played_at if payload.played_at is not None else sub.played_at
    if new_played_at.tzinfo is None:
        new_played_at = new_played_at.replace(tzinfo=UTC)

    sanitized_extra = validate_submission_against_game(
        score=new_score,
        played_at=new_played_at,
        notes=new_notes,
        extra_data=new_extra,
        cfg=cfg,
    )

    sub.score = new_score
    sub.notes = new_notes.strip() if new_notes else None
    sub.extra_data = sanitized_extra
    sub.played_at = new_played_at
    if payload.status is not None:
        sub.status = payload.status
    if payload.weight is not None:
        sub.weight = payload.weight
    sub.updated_at = datetime.now(UTC)

    await db.commit()
    await db.refresh(sub)
    return submission_to_out(sub, viewer=admin)


@router.delete("/submissions/{submission_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete_submission(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    res = await db.execute(select(ScoreSubmission).where(ScoreSubmission.id == submission_id))
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")
    await db.delete(sub)
    await db.commit()
