from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.games import router as games_router
from app.api.health import router as health_router
from app.api.submissions import router as submissions_router
from app.auth.dependencies import get_current_user_optional
from app.auth.oidc import close_oidc_client
from app.auth.session import sanitize_next_path
from app.config import Settings, get_settings
from app.db.demo_seed import ensure_dev_personas
from app.db.models import User
from app.db.session import dispose_engine, get_session_factory

CSP_POLICY = (
    "default-src 'self'; "
    "frame-ancestors 'none'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:"
)


class MaxBodySizeMiddleware:
    """Reject HTTP requests whose body exceeds max_bytes with 413 Content Too Large."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    response = JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content={"detail": "Request body too large."},
                    )
                    await response(scope, receive, send)
                    return
            except ValueError:
                pass

        received_bytes = 0

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body", b"")
                received_bytes += len(body)
                if received_bytes > self.max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail="Request body too large.",
                    )
            return message

        await self.app(scope, limited_receive, send)


class SecurityHeadersMiddleware:
    """Attach defensive security headers to every HTTP response."""

    def __init__(self, app: ASGIApp, is_https: bool) -> None:
        self.app = app
        self.is_https = is_https

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        is_api_path = path == "/api" or path.startswith("/api/")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
                headers.setdefault("Content-Security-Policy", CSP_POLICY)
                if is_api_path:
                    headers.setdefault("Cache-Control", "no-store")
                if self.is_https:
                    headers.setdefault(
                        "Strict-Transport-Security",
                        "max-age=31536000; includeSubDomains",
                    )
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _build_allowed_hosts(settings: Settings) -> list[str]:
    parsed = urlparse(settings.auth_url)
    hosts: list[str] = []
    for candidate in (
        parsed.netloc,
        parsed.hostname,
        "localhost",
        "localhost:8000",
        "127.0.0.1",
        "127.0.0.1:8000",
    ):
        if candidate and candidate not in hosts:
            hosts.append(candidate)
    if settings.app_env == "test" and "testserver" not in hosts:
        hosts.append("testserver")
    return hosts


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.validate_startup_safety()

    if settings.dev_auth_bypass and settings.app_env == "development":
        factory = get_session_factory()
        async with factory() as session:
            await ensure_dev_personas(session)

    try:
        yield
    finally:
        await close_oidc_client()
        await dispose_engine()


def create_app(*, static_dir: Path | None = None) -> FastAPI:
    settings = get_settings()
    is_prod = settings.app_env == "production"

    app = FastAPI(
        title="Rankd API",
        version="0.3.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    app.add_middleware(MaxBodySizeMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_build_allowed_hosts(settings))
    app.add_middleware(SecurityHeadersMiddleware, is_https=settings.is_https)

    app.include_router(health_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(games_router, prefix="/api")
    app.include_router(submissions_router, prefix="/api")
    app.include_router(admin_router, prefix="/api")

    resolved_static_dir = (
        static_dir if static_dir is not None else Path(__file__).resolve().parent.parent / "static"
    )
    if resolved_static_dir.is_dir():
        assets_dir = resolved_static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        index_file = resolved_static_dir / "index.html"
        resolved_index = index_file.resolve()
        resolved_static = resolved_static_dir.resolve()

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(
            full_path: str,
            request: Request,
            user: User | None = Depends(get_current_user_optional),
            current_settings: Settings = Depends(get_settings),
        ) -> Response:
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found.")
            candidate = (resolved_static_dir / full_path).resolve()
            if (
                full_path
                and candidate != resolved_index
                and candidate.is_file()
                and resolved_static in candidate.parents
            ):
                return FileResponse(candidate)

            oidc_enforced = bool(
                current_settings.auth_issuer
                and current_settings.auth_client_id
                and not current_settings.dev_auth_bypass
            )
            if oidc_enforced and user is None and "auth_error" not in request.query_params:
                raw_next = f"/{full_path}" if full_path else "/"
                if request.url.query:
                    raw_next = f"{raw_next}?{request.url.query}"
                safe_next = sanitize_next_path(raw_next)
                login_target = f"/api/auth/login?{urlencode({'next': safe_next})}"
                return RedirectResponse(
                    url=login_target,
                    status_code=status.HTTP_302_FOUND,
                    headers={"Cache-Control": "no-store"},
                )

            headers = {"Cache-Control": "no-store"} if oidc_enforced else None
            return FileResponse(index_file, headers=headers)

    return app


app = create_app()
