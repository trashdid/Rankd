from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from fastapi import HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings

SESSION_COOKIE_NAME = "rankd_session"
OIDC_STATE_COOKIE_NAME = "rankd_oidc_state"
ID_TOKEN_COOKIE_NAME = "rankd_id_token"
OIDC_STATE_MAX_AGE_SECONDS = 600
OIDC_STATE_MAX_ENTRIES = 5
MAX_NEXT_PATH_LENGTH = 512
MAX_ID_TOKEN_COOKIE_BYTES = 3800


def sanitize_next_path(next_path: str | None) -> str:
    """Validate and normalize an internal relative return path, preventing open redirects."""
    if not next_path or len(next_path) > MAX_NEXT_PATH_LENGTH:
        return "/"
    if not next_path.startswith("/") or next_path.startswith("//") or "\\" in next_path:
        return "/"
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in next_path):
        return "/"
    parsed = urlparse(next_path)
    if parsed.scheme or parsed.netloc:
        return "/"
    if parsed.path == "/api" or parsed.path.startswith("/api/"):
        return "/"
    return next_path


def _serializer(settings: Settings, salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key=settings.effective_auth_secret, salt=salt)


def create_session_token(user_id: UUID, session_version: int, settings: Settings) -> str:
    s = _serializer(settings, salt="rankd-session-v1")
    return str(s.dumps({"uid": str(user_id), "sv": session_version}))


def read_session_token(token: str, settings: Settings) -> tuple[UUID, int] | None:
    s = _serializer(settings, salt="rankd-session-v1")
    try:
        data: Any = s.loads(token, max_age=settings.session_max_age_seconds)
    except BadSignature, SignatureExpired:
        return None
    if not isinstance(data, dict) or "uid" not in data or "sv" not in data:
        return None
    sv = data["sv"]
    if not isinstance(sv, int) or isinstance(sv, bool):
        return None
    try:
        return UUID(str(data["uid"])), sv
    except ValueError:
        return None


def set_session_cookie(
    response: Response, user_id: UUID, session_version: int, settings: Settings
) -> None:
    token = create_session_token(user_id, session_version, settings)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_max_age_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def set_oidc_state_cookie(
    response: Response, entries: list[dict[str, str]], settings: Settings
) -> None:
    bounded = entries[-OIDC_STATE_MAX_ENTRIES:]
    s = _serializer(settings, salt="rankd-oidc-state-v1")
    token = str(s.dumps(bounded))
    response.set_cookie(
        key=OIDC_STATE_COOKIE_NAME,
        value=token,
        max_age=OIDC_STATE_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def read_oidc_state_entries(request: Request, settings: Settings) -> list[dict[str, str]]:
    raw = request.cookies.get(OIDC_STATE_COOKIE_NAME)
    if not raw:
        return []
    s = _serializer(settings, salt="rankd-oidc-state-v1")
    try:
        data: Any = s.loads(raw, max_age=OIDC_STATE_MAX_AGE_SECONDS)
    except BadSignature, SignatureExpired:
        return []
    if isinstance(data, dict):
        return [{str(k): str(v) for k, v in data.items()}]
    if isinstance(data, list):
        entries = [
            {str(k): str(v) for k, v in item.items()} for item in data if isinstance(item, dict)
        ]
        return entries[-OIDC_STATE_MAX_ENTRIES:]
    return []


def clear_oidc_state_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=OIDC_STATE_COOKIE_NAME,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def set_id_token_cookie(response: Response, id_token: str | None, settings: Settings) -> None:
    if not id_token or len(id_token.encode("utf-8")) > MAX_ID_TOKEN_COOKIE_BYTES:
        return
    response.set_cookie(
        key=ID_TOKEN_COOKIE_NAME,
        value=id_token,
        max_age=settings.session_max_age_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/auth/logout",
    )


def read_id_token_cookie(request: Request) -> str | None:
    raw = request.cookies.get(ID_TOKEN_COOKIE_NAME)
    return raw if raw else None


def clear_id_token_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=ID_TOKEN_COOKIE_NAME,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/auth/logout",
    )


def enforce_csrf(request: Request, settings: Settings) -> None:
    """Protect mutating endpoints against cross-site form CSRF."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return

    if request.headers.get("X-Requested-With") != "Rankd":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid X-Requested-With header.",
        )

    expected_netloc = urlparse(settings.auth_url).netloc.lower()
    origin = request.headers.get("Origin")
    if origin:
        actual = urlparse(origin)
        if actual.netloc.lower() != expected_netloc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin mismatch.",
            )
    else:
        referer = request.headers.get("Referer")
        if referer and urlparse(referer).netloc.lower() != expected_netloc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Referer mismatch.",
            )
