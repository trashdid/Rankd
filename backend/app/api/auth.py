import hashlib
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user_optional
from app.auth.oidc import AuthentikOIDCClient, generate_pkce_pair, get_oidc_client
from app.auth.session import (
    clear_oidc_state_cookie,
    clear_session_cookie,
    enforce_csrf,
    read_oidc_state_entries,
    set_oidc_state_cookie,
    set_session_cookie,
)
from app.config import Settings, get_settings
from app.db.demo_seed import ensure_dev_personas
from app.db.models import User
from app.db.session import get_db
from app.schemas.dto import DevPersonaOut, DevSwitchRequest, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


class AuthMeResponse(BaseModel):
    user: UserOut | None
    dev_auth_bypass: bool


def _get_oidc(settings: Settings = Depends(get_settings)) -> AuthentikOIDCClient:
    return get_oidc_client(settings)


@router.get("/me", response_model=AuthMeResponse)
async def auth_me(
    user: User | None = Depends(get_current_user_optional),
    settings: Settings = Depends(get_settings),
) -> AuthMeResponse:
    return AuthMeResponse(
        user=UserOut.model_validate(user) if user is not None else None,
        dev_auth_bypass=settings.dev_auth_bypass,
    )


@router.get("/login")
async def auth_login(
    request: Request,
    settings: Settings = Depends(get_settings),
    oidc: AuthentikOIDCClient = Depends(_get_oidc),
) -> RedirectResponse:
    if not settings.auth_issuer or not settings.auth_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OIDC is not configured on this instance.",
        )

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier, code_challenge = generate_pkce_pair()
    authorize_url = await oidc.build_authorize_url(
        state=state,
        nonce=nonce,
        code_challenge=code_challenge,
    )
    existing_entries = read_oidc_state_entries(request, settings)
    existing_entries.append({"state": state, "nonce": nonce, "code_verifier": code_verifier})
    response = RedirectResponse(url=authorize_url, status_code=status.HTTP_302_FOUND)
    set_oidc_state_cookie(response, existing_entries, settings)
    return response


async def _upsert_oidc_user(
    db: AsyncSession,
    *,
    sub: str,
    username: str,
    display_name: str,
    email: str,
    is_admin: bool,
    now: datetime,
) -> User:
    async def _run_upsert(candidate_username: str) -> User:
        stmt = (
            pg_insert(User)
            .values(
                id=uuid.uuid4(),
                authentik_sub=sub,
                username=candidate_username,
                display_name=display_name,
                email=email,
                is_admin=is_admin,
                created_at=now,
                last_login_at=now,
            )
            .on_conflict_do_update(
                index_elements=[User.authentik_sub],
                set_={
                    "username": candidate_username,
                    "display_name": display_name,
                    "email": email,
                    "is_admin": is_admin,
                    "last_login_at": now,
                },
            )
            .returning(User)
        )
        res = await db.execute(stmt)
        user = res.scalar_one()
        await db.commit()
        return user

    try:
        return await _run_upsert(username)
    except IntegrityError:
        await db.rollback()
        suffix = hashlib.sha256(sub.encode("utf-8")).hexdigest()[:8]
        disambiguated = f"{username[:91]}-{suffix}"
        return await _run_upsert(disambiguated)


@router.get("/callback", response_model=None)
async def auth_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    oidc: AuthentikOIDCClient = Depends(_get_oidc),
) -> Response:
    entries = read_oidc_state_entries(request, settings)
    matched: dict[str, str] | None = None
    remaining: list[dict[str, str]] = []
    for entry in entries:
        if matched is None and secrets.compare_digest(entry.get("state", ""), state):
            matched = entry
        else:
            remaining.append(entry)

    if matched is None:
        err_response = JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Invalid or expired OIDC state."},
        )
        if not entries:
            clear_oidc_state_cookie(err_response, settings)
        return err_response

    try:
        claims = await oidc.exchange_code_and_verify(
            code=code,
            code_verifier=matched["code_verifier"],
            expected_nonce=matched["nonce"],
        )
    except Exception:
        err_response = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": "OIDC token exchange or verification failed."},
        )
        if remaining:
            set_oidc_state_cookie(err_response, remaining, settings)
        else:
            clear_oidc_state_cookie(err_response, settings)
        return err_response

    is_admin = settings.authentik_admin_group in claims.groups
    now = datetime.now(UTC)

    user = await _upsert_oidc_user(
        db,
        sub=claims.sub,
        username=claims.username,
        display_name=claims.display_name,
        email=claims.email,
        is_admin=is_admin,
        now=now,
    )

    if user.is_disabled:
        disabled_resp = JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"detail": "Account is disabled."},
        )
        clear_session_cookie(disabled_resp, settings)
        if remaining:
            set_oidc_state_cookie(disabled_resp, remaining, settings)
        else:
            clear_oidc_state_cookie(disabled_resp, settings)
        return disabled_resp

    redirect_target = f"{settings.auth_url.rstrip('/')}/"
    response = RedirectResponse(url=redirect_target, status_code=status.HTTP_302_FOUND)
    if remaining:
        set_oidc_state_cookie(response, remaining, settings)
    else:
        clear_oidc_state_cookie(response, settings)
    set_session_cookie(response, user.id, user.session_version, settings)
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def auth_logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
    settings: Settings = Depends(get_settings),
) -> None:
    enforce_csrf(request, settings)
    if current_user is not None:
        current_user.session_version += 1
        await db.commit()
    clear_session_cookie(response, settings)


@router.get("/dev-users", response_model=list[DevPersonaOut])
async def list_dev_users(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DevPersonaOut]:
    if not settings.dev_auth_bypass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    await ensure_dev_personas(db)
    res = await db.execute(select(User).order_by(User.is_admin.desc(), User.display_name.asc()))
    users = res.scalars().all()
    return [
        DevPersonaOut(
            id=u.id,
            username=u.username,
            display_name=u.display_name,
            is_admin=u.is_admin,
        )
        for u in users
    ]


@router.post("/dev-switch", response_model=UserOut)
async def dev_switch_user(
    payload: DevSwitchRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    if not settings.dev_auth_bypass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    enforce_csrf(request, settings)

    res = await db.execute(select(User).where(User.id == payload.user_id))
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.is_disabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    user.last_login_at = datetime.now(UTC)
    await db.commit()
    set_session_cookie(response, user.id, user.session_version, settings)
    return UserOut.model_validate(user)
