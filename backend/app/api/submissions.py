import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.serializers import compute_edit_window, parse_game_config, submission_to_out
from app.auth.dependencies import require_user
from app.config import Settings, get_settings
from app.db.models import Game, ScoreSubmission, TeamMember, User
from app.db.session import get_db
from app.schemas.dto import GameConfig, SubmissionCreate, SubmissionOut, SubmissionUpdate
from app.scoring.engine import compute_timeframe_bounds

router = APIRouter(prefix="/submissions", tags=["submissions"])

MAX_FUTURE_SKEW = timedelta(minutes=5)
MIN_PLAYED_AT = datetime(2000, 1, 1, tzinfo=UTC)
MAX_EXTRA_FIELD_TEXT_LEN = 250


def validate_submission_against_game(
    *,
    score: Decimal,
    played_at: datetime,
    notes: str | None,
    extra_data: dict[str, Any],
    cfg: GameConfig,
) -> dict[str, str | int | float]:
    if cfg.min_score is not None and score < cfg.min_score:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Score must be at least {cfg.min_score}.",
        )
    if cfg.max_score is not None and score > cfg.max_score:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Score must be at most {cfg.max_score}.",
        )
    now = datetime.now(UTC)
    if played_at < MIN_PLAYED_AT:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="played_at cannot be earlier than 2000-01-01T00:00:00Z.",
        )
    if played_at > now + MAX_FUTURE_SKEW:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="played_at cannot be in the future.",
        )
    if cfg.require_notes and not (notes and notes.strip()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Notes are required for this game.",
        )

    allowed_keys = {field_def.key for field_def in cfg.custom_fields}
    unknown_keys = sorted(set(extra_data.keys()) - allowed_keys)
    if unknown_keys:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown custom field(s): {', '.join(unknown_keys)}.",
        )

    sanitized: dict[str, str | int | float] = {}
    for field_def in cfg.custom_fields:
        val = extra_data.get(field_def.key)
        if val is None:
            if field_def.required:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Custom field '{field_def.label}' is required.",
                )
            continue

        if isinstance(val, (dict, list, bool)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Custom field '{field_def.label}' must be a scalar value.",
            )

        if field_def.field_type == "number":
            if isinstance(val, str):
                stripped = val.strip()
                if stripped == "":
                    if field_def.required:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"Custom field '{field_def.label}' is required.",
                        )
                    continue
                try:
                    parsed = float(stripped)
                except ValueError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Custom field '{field_def.label}' must be a finite number.",
                    ) from exc
                if not math.isfinite(parsed):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Custom field '{field_def.label}' must be a finite number.",
                    )
                sanitized[field_def.key] = parsed
            elif isinstance(val, (int, float)):
                if not math.isfinite(val):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Custom field '{field_def.label}' must be a finite number.",
                    )
                sanitized[field_def.key] = val
            else:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Custom field '{field_def.label}' must be a finite number.",
                )
        else:
            text_val = str(val).strip()
            if text_val == "":
                if field_def.required:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Custom field '{field_def.label}' is required.",
                    )
                continue
            if len(text_val) > MAX_EXTRA_FIELD_TEXT_LEN:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Custom field '{field_def.label}' must be at most "
                        f"{MAX_EXTRA_FIELD_TEXT_LEN} characters."
                    ),
                )
            if (
                field_def.field_type == "select"
                and field_def.options
                and text_val not in field_def.options
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Invalid option for '{field_def.label}'.",
                )
            sanitized[field_def.key] = text_val

    return sanitized


async def _enforce_daily_submission_limit(
    *,
    db: AsyncSession,
    game_id: UUID,
    user_id: UUID,
    played_at: datetime,
    cfg: GameConfig,
    tz_name: str,
    exclude_submission_id: UUID | None = None,
) -> None:
    limit = cfg.max_submissions_per_day
    if limit is None:
        return
    bounds = compute_timeframe_bounds("day", tz_name=tz_name, now=played_at)
    assert bounds is not None
    start_utc, end_utc = bounds
    stmt = select(func.count(ScoreSubmission.id)).where(
        ScoreSubmission.game_id == game_id,
        ScoreSubmission.user_id == user_id,
        ScoreSubmission.status != "rejected",
        ScoreSubmission.played_at >= start_utc,
        ScoreSubmission.played_at < end_utc,
    )
    if exclude_submission_id is not None:
        stmt = stmt.where(ScoreSubmission.id != exclude_submission_id)
    existing_count = (await db.execute(stmt)).scalar_one()
    if existing_count >= limit:
        if limit == 1:
            detail = (
                "You can only submit 1 score per day for this game. "
                "Edit your existing submission instead."
            )
        else:
            detail = f"You can submit at most {limit} scores per day for this game."
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=detail,
        )


async def _load_submission(db: AsyncSession, submission_id: UUID) -> ScoreSubmission | None:
    res = await db.execute(
        select(ScoreSubmission)
        .where(ScoreSubmission.id == submission_id)
        .options(
            selectinload(ScoreSubmission.game),
            selectinload(ScoreSubmission.user),
            selectinload(ScoreSubmission.team),
        )
    )
    return res.scalar_one_or_none()


@router.get("/mine", response_model=list[SubmissionOut])
async def list_my_submissions(
    game_id: UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_user),
) -> list[SubmissionOut]:
    stmt = (
        select(ScoreSubmission)
        .where(ScoreSubmission.user_id == current_user.id)
        .options(
            selectinload(ScoreSubmission.game),
            selectinload(ScoreSubmission.user),
            selectinload(ScoreSubmission.team),
        )
        .order_by(ScoreSubmission.played_at.desc(), ScoreSubmission.created_at.desc())
        .limit(limit)
    )
    if game_id is not None:
        stmt = stmt.where(ScoreSubmission.game_id == game_id)
    res = await db.execute(stmt)
    return [submission_to_out(s, viewer=current_user) for s in res.scalars().all()]


@router.post("", response_model=SubmissionOut, status_code=status.HTTP_201_CREATED)
async def create_submission(
    payload: SubmissionCreate,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(require_user),
) -> SubmissionOut:
    if settings.submission_rate_limit_per_minute > 0:
        window_start = datetime.now(UTC) - timedelta(minutes=1)
        count_res = await db.execute(
            select(func.count(ScoreSubmission.id)).where(
                ScoreSubmission.user_id == current_user.id,
                ScoreSubmission.created_at >= window_start,
            )
        )
        recent_count = count_res.scalar_one()
        if recent_count >= settings.submission_rate_limit_per_minute:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many submissions. Please wait a minute before submitting again.",
                headers={"Retry-After": "60"},
            )
    game_res = await db.execute(select(Game).where(Game.id == payload.game_id))
    game = game_res.scalar_one_or_none()
    if game is None or not game.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active game not found.")

    cfg = parse_game_config(game)
    played_at = payload.played_at or datetime.now(UTC)
    if played_at.tzinfo is None:
        played_at = played_at.replace(tzinfo=UTC)

    sanitized_extra = validate_submission_against_game(
        score=payload.score,
        played_at=played_at,
        notes=payload.notes,
        extra_data=payload.extra_data,
        cfg=cfg,
    )
    await _enforce_daily_submission_limit(
        db=db,
        game_id=game.id,
        user_id=current_user.id,
        played_at=played_at,
        cfg=cfg,
        tz_name=settings.app_timezone,
    )

    membership_res = await db.execute(
        select(TeamMember).where(
            TeamMember.game_id == game.id,
            TeamMember.user_id == current_user.id,
        )
    )
    membership = membership_res.scalar_one_or_none()

    sub = ScoreSubmission(
        game_id=game.id,
        user_id=current_user.id,
        team_id=membership.team_id if membership is not None else None,
        score=payload.score,
        weight=Decimal("1.0000"),
        extra_data=sanitized_extra,
        notes=payload.notes.strip() if payload.notes else None,
        status="approved" if cfg.auto_approve else "pending",
        played_at=played_at,
    )
    db.add(sub)
    await db.commit()

    loaded = await _load_submission(db, sub.id)
    assert loaded is not None
    return submission_to_out(loaded, viewer=current_user)


@router.patch("/{submission_id}", response_model=SubmissionOut)
async def update_submission(
    submission_id: UUID,
    payload: SubmissionUpdate,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(require_user),
) -> SubmissionOut:
    sub = await _load_submission(db, submission_id)
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")

    cfg = parse_game_config(sub.game)
    can_edit, _ = compute_edit_window(sub, cfg, current_user)
    if not can_edit:
        if sub.user_id != current_user.id and not current_user.is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only edit your own submissions.",
            )
        if not sub.game.is_active and not current_user.is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Submissions cannot be edited on an archived game.",
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-edit window has expired for this submission.",
        )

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
    if payload.played_at is not None:
        await _enforce_daily_submission_limit(
            db=db,
            game_id=sub.game_id,
            user_id=sub.user_id,
            played_at=new_played_at,
            cfg=cfg,
            tz_name=settings.app_timezone,
            exclude_submission_id=sub.id,
        )

    sub.score = new_score
    sub.notes = new_notes.strip() if new_notes else None
    sub.extra_data = sanitized_extra
    sub.played_at = new_played_at
    if not cfg.auto_approve and not current_user.is_admin:
        sub.status = "pending"
    sub.updated_at = datetime.now(UTC)

    await db.commit()
    loaded = await _load_submission(db, sub.id)
    assert loaded is not None
    return submission_to_out(loaded, viewer=current_user)


@router.delete("/{submission_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_submission(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_user),
) -> None:
    sub = await _load_submission(db, submission_id)
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")

    cfg = parse_game_config(sub.game)
    can_edit, _ = compute_edit_window(sub, cfg, current_user)
    if not can_edit:
        if sub.user_id != current_user.id and not current_user.is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only delete your own submissions.",
            )
        if not sub.game.is_active and not current_user.is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Submissions cannot be deleted on an archived game.",
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-delete window has expired for this submission.",
        )

    await db.delete(sub)
    await db.commit()
