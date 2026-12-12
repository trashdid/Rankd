import asyncio
import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.dto import HealthOut

router = APIRouter(tags=["health"])

_health_lock = asyncio.Lock()
_health_cache_key: tuple[str, bool] | None = None
_health_cache_value: HealthOut | None = None
_health_cache_expires_at: float = 0.0


def reset_health_cache() -> None:
    global _health_cache_key, _health_cache_value, _health_cache_expires_at
    _health_cache_key = None
    _health_cache_value = None
    _health_cache_expires_at = 0.0


@router.get("/health", response_model=HealthOut)
async def health_check(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthOut:
    global _health_cache_key, _health_cache_value, _health_cache_expires_at

    cache_key = (settings.app_env, settings.dev_auth_bypass)
    now = time.monotonic()
    if (
        settings.health_cache_ttl_seconds > 0
        and _health_cache_value is not None
        and _health_cache_key == cache_key
        and now < _health_cache_expires_at
    ):
        return _health_cache_value

    async with _health_lock:
        now = time.monotonic()
        if (
            settings.health_cache_ttl_seconds > 0
            and _health_cache_value is not None
            and _health_cache_key == cache_key
            and now < _health_cache_expires_at
        ):
            return _health_cache_value

        try:
            await db.execute(text("SELECT 1"))
            ver_res = await db.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
            raw_head = str(ver_res.scalar_one_or_none() or "unknown")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database unavailable.",
            ) from exc

        migration_head = "redacted" if settings.app_env == "production" else raw_head
        result = HealthOut(
            status="ok",
            database="ok",
            migration_head=migration_head,
            dev_auth_bypass=settings.dev_auth_bypass,
        )
        if settings.health_cache_ttl_seconds > 0:
            _health_cache_key = cache_key
            _health_cache_value = result
            _health_cache_expires_at = time.monotonic() + settings.health_cache_ttl_seconds
        return result
