from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.session import SESSION_COOKIE_NAME, enforce_csrf, read_session_token
from app.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_db


async def get_current_user_optional(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    parsed = read_session_token(token, settings)
    if parsed is None:
        return None
    user_id, session_version = parsed
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or user.is_disabled or user.session_version != session_version:
        return None
    return user


async def require_user(
    request: Request,
    user: User | None = Depends(get_current_user_optional),
    settings: Settings = Depends(get_settings),
) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    enforce_csrf(request, settings)
    return user


async def require_admin(user: User = Depends(require_user)) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return user
