import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
from authlib.jose import JoseError, JsonWebKey, JsonWebToken

from app.config import Settings

OIDC_CACHE_TTL_SECONDS = 900.0


@dataclass(frozen=True, slots=True)
class OIDCUserClaims:
    sub: str
    username: str
    display_name: str
    email: str
    groups: tuple[str, ...]
    id_token: str | None = None


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _extract_groups_claim(claims: dict[str, Any], claim_path: str) -> tuple[str, ...]:
    """Extract a list/string of group names from a flat or dot-delimited OIDC claim path."""
    current: Any = claims
    for part in claim_path.split("."):
        if not isinstance(current, dict) or part not in current:
            return ()
        current = current[part]
    if isinstance(current, list):
        return tuple(str(g) for g in current)
    if isinstance(current, str) and current:
        return (current,)
    return ()


class OIDCClient:
    """Async OpenID Connect Authorization Code + PKCE client."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._http: httpx.AsyncClient | None = None
        self._discovery_cache: dict[str, Any] | None = None
        self._discovery_expires_at: float = 0.0
        self._jwks_cache: dict[str, Any] | None = None
        self._jwks_expires_at: float = 0.0

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(timeout=10.0)
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()
        self._http = None

    def _discovery_url(self) -> str:
        issuer = self._settings.auth_issuer.rstrip("/")
        if issuer.endswith("/.well-known/openid-configuration"):
            return issuer
        return f"{issuer}/.well-known/openid-configuration"

    async def get_discovery(self, *, force_refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if (
            not force_refresh
            and self._discovery_cache is not None
            and now < self._discovery_expires_at
        ):
            return self._discovery_cache
        client = self._get_http_client()
        resp = await client.get(self._discovery_url())
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        self._discovery_cache = data
        self._discovery_expires_at = now + OIDC_CACHE_TTL_SECONDS
        return data

    async def get_jwks(self, jwks_uri: str, *, force_refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if not force_refresh and self._jwks_cache is not None and now < self._jwks_expires_at:
            return self._jwks_cache
        client = self._get_http_client()
        resp = await client.get(jwks_uri)
        resp.raise_for_status()
        jwks_data: dict[str, Any] = resp.json()
        self._jwks_cache = jwks_data
        self._jwks_expires_at = now + OIDC_CACHE_TTL_SECONDS
        return jwks_data

    def callback_url(self) -> str:
        return f"{self._settings.auth_url.rstrip('/')}/api/auth/callback"

    async def build_authorize_url(self, state: str, nonce: str, code_challenge: str) -> str:
        discovery = await self.get_discovery()
        auth_endpoint = str(discovery["authorization_endpoint"])
        params = {
            "response_type": "code",
            "client_id": self._settings.auth_client_id,
            "redirect_uri": self.callback_url(),
            "scope": self._settings.auth_scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{auth_endpoint}?{urlencode(params)}"

    async def build_logout_url(self, *, id_token_hint: str | None = None) -> str | None:
        discovery = await self.get_discovery()
        end_session_endpoint = discovery.get("end_session_endpoint")
        if not end_session_endpoint:
            return None
        params: dict[str, str] = {
            "client_id": self._settings.auth_client_id,
            "post_logout_redirect_uri": f"{self._settings.auth_url.rstrip('/')}/",
        }
        if id_token_hint:
            params["id_token_hint"] = id_token_hint
        endpoint_str = str(end_session_endpoint)
        separator = "&" if "?" in endpoint_str else "?"
        return f"{endpoint_str}{separator}{urlencode(params)}"

    async def exchange_code_and_verify(
        self,
        code: str,
        code_verifier: str,
        expected_nonce: str,
    ) -> OIDCUserClaims:
        discovery = await self.get_discovery()
        token_endpoint = str(discovery["token_endpoint"])
        jwks_uri = str(discovery["jwks_uri"])
        issuer = str(discovery["issuer"])

        client = self._get_http_client()
        token_resp = await client.post(
            token_endpoint,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.callback_url(),
                "client_id": self._settings.auth_client_id,
                "client_secret": self._settings.auth_client_secret,
                "code_verifier": code_verifier,
            },
            headers={"Accept": "application/json"},
        )
        token_resp.raise_for_status()
        tokens: dict[str, Any] = token_resp.json()

        id_token = str(tokens["id_token"])
        jwt = JsonWebToken(["RS256", "ES256", "PS256"])
        claims_options = {
            "iss": {"essential": True, "value": issuer},
            "aud": {"essential": True, "value": self._settings.auth_client_id},
            "nonce": {"essential": True, "value": expected_nonce},
        }

        jwks_data = await self.get_jwks(jwks_uri)
        try:
            key_set = JsonWebKey.import_key_set(jwks_data)
            claims = jwt.decode(id_token, key_set, claims_options=claims_options)
        except JoseError, ValueError, KeyError:
            jwks_data = await self.get_jwks(jwks_uri, force_refresh=True)
            key_set = JsonWebKey.import_key_set(jwks_data)
            claims = jwt.decode(id_token, key_set, claims_options=claims_options)
        claims.validate()

        merged: dict[str, Any] = dict(claims)
        groups_claim = self._settings.auth_groups_claim
        userinfo_endpoint = discovery.get("userinfo_endpoint")
        access_token = tokens.get("access_token")
        if userinfo_endpoint and access_token and not _extract_groups_claim(merged, groups_claim):
            ui_resp = await client.get(
                str(userinfo_endpoint),
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if ui_resp.status_code == 200:
                ui_data: dict[str, Any] = ui_resp.json()
                for k, v in ui_data.items():
                    merged.setdefault(k, v)

        sub = str(merged["sub"])
        username = str(
            merged.get("preferred_username") or merged.get("nickname") or merged.get("email") or sub
        )[:100]
        display_name = str(merged.get("name") or username)[:150]
        email = str(merged.get("email") or "")[:255]
        groups = _extract_groups_claim(merged, groups_claim)

        return OIDCUserClaims(
            sub=sub,
            username=username,
            display_name=display_name,
            email=email,
            groups=groups,
            id_token=id_token,
        )


_oidc_client: OIDCClient | None = None


def get_oidc_client(settings: Settings) -> OIDCClient:
    global _oidc_client
    if _oidc_client is None:
        _oidc_client = OIDCClient(settings)
    elif _oidc_client._settings is not settings:
        issuer_changed = _oidc_client._settings.auth_issuer != settings.auth_issuer
        _oidc_client._settings = settings
        if issuer_changed:
            _oidc_client._discovery_cache = None
            _oidc_client._discovery_expires_at = 0.0
            _oidc_client._jwks_cache = None
            _oidc_client._jwks_expires_at = 0.0
    return _oidc_client


async def close_oidc_client() -> None:
    global _oidc_client
    if _oidc_client is not None:
        await _oidc_client.aclose()
        _oidc_client = None
