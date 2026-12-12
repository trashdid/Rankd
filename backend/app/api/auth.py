import hashlib
import secrets
import uuid
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user_optional
from app.auth.oidc import OIDCClient, generate_pkce_pair, get_oidc_client
from app.auth.session import (
    clear_id_token_cookie,
    clear_oidc_state_cookie,
    clear_session_cookie,
    enforce_csrf,
    read_id_token_cookie,
    read_oidc_state_entries,
    sanitize_next_path,
    set_id_token_cookie,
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
    oidc_configured: bool


class LogoutResponse(BaseModel):
    logout_url: str | None = None


ALLOWED_AUTH_ERROR_CODES = frozenset(
    {"oidc_denied", "oidc_failed", "account_disabled", "invalid_state"}
)


def _auth_error_redirect(
    error_code: str,
    settings: Settings,
    *,
    remaining_states: list[dict[str, str]] | None = None,
    clear_state_cookie: bool = False,
    clear_session: bool = False,
) -> RedirectResponse:
    safe_code = error_code if error_code in ALLOWED_AUTH_ERROR_CODES else "oidc_failed"
    target = f"{settings.auth_url.rstrip('/')}/?auth_error={safe_code}"
    resp = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    if clear_session:
        clear_session_cookie(resp, settings)
        clear_id_token_cookie(resp, settings)
    if remaining_states:
        set_oidc_state_cookie(resp, remaining_states, settings)
    elif clear_state_cookie:
        clear_oidc_state_cookie(resp, settings)
    return resp


def _get_oidc(settings: Settings = Depends(get_settings)) -> OIDCClient:
    return get_oidc_client(settings)


@router.get("/me", response_model=AuthMeResponse)
async def auth_me(
    user: User | None = Depends(get_current_user_optional),
    settings: Settings = Depends(get_settings),
) -> AuthMeResponse:
    return AuthMeResponse(
        user=UserOut.model_validate(user) if user is not None else None,
        dev_auth_bypass=settings.dev_auth_bypass,
        oidc_configured=bool(settings.auth_issuer and settings.auth_client_id),
    )


@router.get("/login")
async def auth_login(
    request: Request,
    next_path: str | None = Query(default=None, alias="next"),
    settings: Settings = Depends(get_settings),
    oidc: OIDCClient = Depends(_get_oidc),
) -> RedirectResponse:
    if not settings.auth_issuer or not settings.auth_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OIDC is not configured on this instance.",
        )

    safe_next = sanitize_next_path(next_path)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier, code_challenge = generate_pkce_pair()
    try:
        authorize_url = await oidc.build_authorize_url(
            state=state,
            nonce=nonce,
            code_challenge=code_challenge,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OIDC provider is currently unreachable.",
        ) from exc

    existing_entries = read_oidc_state_entries(request, settings)
    existing_entries.append(
        {
            "state": state,
            "nonce": nonce,
            "code_verifier": code_verifier,
            "next": safe_next,
        }
    )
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
                oidc_sub=sub,
                username=candidate_username,
                display_name=display_name,
                email=email,
                is_admin=is_admin,
                created_at=now,
                last_login_at=now,
            )
            .on_conflict_do_update(
                index_elements=[User.oidc_sub],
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
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    oidc: OIDCClient = Depends(_get_oidc),
) -> Response:
    entries = read_oidc_state_entries(request, settings)
    matched: dict[str, str] | None = None
    remaining: list[dict[str, str]] = []
    if state:
        for entry in entries:
            if matched is None and secrets.compare_digest(entry.get("state", ""), state):
                matched = entry
            else:
                remaining.append(entry)
    else:
        remaining = list(entries)

    if matched is None:
        return _auth_error_redirect(
            "invalid_state",
            settings,
            clear_state_cookie=not entries,
        )

    if error is not None:
        err_code = "oidc_denied" if error == "access_denied" else "oidc_failed"
        return _auth_error_redirect(
            err_code,
            settings,
            remaining_states=remaining,
            clear_state_cookie=not remaining,
        )

    if not code:
        return _auth_error_redirect(
            "oidc_failed",
            settings,
            remaining_states=remaining,
            clear_state_cookie=not remaining,
        )

    try:
        claims = await oidc.exchange_code_and_verify(
            code=code,
            code_verifier=matched["code_verifier"],
            expected_nonce=matched["nonce"],
        )
    except Exception:
        return _auth_error_redirect(
            "oidc_failed",
            settings,
            remaining_states=remaining,
            clear_state_cookie=not remaining,
        )

    is_admin = settings.auth_admin_group in claims.groups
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
        return _auth_error_redirect(
            "account_disabled",
            settings,
            remaining_states=remaining,
            clear_state_cookie=not remaining,
            clear_session=True,
        )

    safe_next = sanitize_next_path(matched.get("next"))
    redirect_target = f"{settings.auth_url.rstrip('/')}{safe_next}"
    response = RedirectResponse(url=redirect_target, status_code=status.HTTP_302_FOUND)
    if remaining:
        set_oidc_state_cookie(response, remaining, settings)
    else:
        clear_oidc_state_cookie(response, settings)
    set_session_cookie(response, user.id, user.session_version, settings)
    set_id_token_cookie(response, claims.id_token, settings)
    return response


@router.post("/logout", response_model=LogoutResponse)
async def auth_logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
    settings: Settings = Depends(get_settings),
    oidc: OIDCClient = Depends(_get_oidc),
) -> LogoutResponse:
    enforce_csrf(request, settings)
    id_token_hint = read_id_token_cookie(request)
    if current_user is not None:
        current_user.session_version += 1
        await db.commit()
    clear_session_cookie(response, settings)
    clear_oidc_state_cookie(response, settings)
    clear_id_token_cookie(response, settings)

    logout_url: str | None = None
    if settings.auth_issuer and settings.auth_client_id and not settings.dev_auth_bypass:
        try:
            logout_url = await oidc.build_logout_url(id_token_hint=id_token_hint)
        except httpx.HTTPError:
            logout_url = None
    return LogoutResponse(logout_url=logout_url)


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
