import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.health import reset_health_cache
from app.auth.oidc import OIDCClient, OIDCUserClaims
from app.auth.session import (
    ID_TOKEN_COOKIE_NAME,
    OIDC_STATE_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    _serializer,
    sanitize_next_path,
)
from app.config import Settings, get_settings
from app.db.models import Game, ScoreSubmission, Team, TeamMember, User
from app.main import create_app

CSRF_HEADERS = {"X-Requested-With": "Rankd"}


async def _switch_persona(client: AsyncClient, username: str) -> dict[str, Any]:
    users_resp = await client.get("/api/auth/dev-users")
    assert users_resp.status_code == 200
    personas: list[dict[str, Any]] = users_resp.json()
    target = next(p for p in personas if p["username"] == username)
    resp = await client.post(
        "/api/auth/dev-switch",
        json={"user_id": target["id"]},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    data: dict[str, Any] = resp.json()
    return data


@pytest.mark.asyncio
async def test_health_and_clean_zero_games_initial_state(client: AsyncClient) -> None:
    health = await client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["migration_head"] == "0004_generalize_oidc_sub"

    # Unauthenticated read endpoints are locked down
    assert (await client.get("/api/games")).status_code == 401
    assert (await client.get("/api/game-templates")).status_code == 401

    await _switch_persona(client, "alice")
    games = await client.get("/api/games")
    assert games.status_code == 200
    assert games.json() == []

    templates = await client.get("/api/game-templates")
    assert templates.status_code == 200
    keys = {t["key"] for t in templates.json()}
    assert {
        "daily_challenge_elo",
        "squad_average",
        "squad_weighted",
        "high_score",
        "time_trial",
        "season_points",
        "tournament",
        "custom",
    } == keys


@pytest.mark.asyncio
async def test_db_constraints_enforced_in_postgres(db_session: AsyncSession) -> None:
    g1 = Game(slug="game-one", name="Game One")
    g2 = Game(slug="game-two", name="Game Two")
    u1 = User(oidc_sub="sub-1", username="u1", display_name="User 1")
    db_session.add_all([g1, g2, u1])
    await db_session.flush()

    t1 = Team(game_id=g1.id, name="Red")
    t2 = Team(game_id=g1.id, name="Blue")
    db_session.add_all([t1, t2])
    await db_session.flush()

    g1_id, g2_id, t1_id, t2_id, u1_id = g1.id, g2.id, t1.id, t2.id, u1.id

    # 1. Valid membership
    m1 = TeamMember(team_id=t1_id, game_id=g1_id, user_id=u1_id, weight=Decimal("1.5"))
    db_session.add(m1)
    await db_session.commit()

    # 2. UNIQUE(game_id, user_id): cannot join second team in same game
    db_session.add(TeamMember(team_id=t2_id, game_id=g1_id, user_id=u1_id, weight=Decimal("1.0")))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # 3. CHECK(weight > 0)
    u2 = User(oidc_sub="sub-2", username="u2", display_name="User 2")
    db_session.add(u2)
    await db_session.flush()
    db_session.add(TeamMember(team_id=t1_id, game_id=g1_id, user_id=u2.id, weight=Decimal("0")))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # 4. Composite FK (team_id, game_id) -> teams(id, game_id) rejects mismatched game_id
    u3 = User(oidc_sub="sub-3", username="u3", display_name="User 3")
    db_session.add(u3)
    await db_session.flush()
    db_session.add(TeamMember(team_id=t1_id, game_id=g2_id, user_id=u3.id, weight=Decimal("1")))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_rbac_and_csrf_enforcement(client: AsyncClient) -> None:
    # Unauthenticated -> 401
    r = await client.get("/api/admin/games")
    assert r.status_code == 401

    # Non-admin user -> 403 on admin routes
    await _switch_persona(client, "alice")
    r_list = await client.get("/api/admin/games")
    assert r_list.status_code == 403
    r_create = await client.post(
        "/api/admin/games",
        json={"slug": "nope", "name": "Nope"},
        headers=CSRF_HEADERS,
    )
    assert r_create.status_code == 403

    # Admin without CSRF header -> 403
    await _switch_persona(client, "admin")
    r_no_csrf = await client.post(
        "/api/admin/games",
        json={"slug": "no-csrf", "name": "No CSRF"},
    )
    assert r_no_csrf.status_code == 403


@pytest.mark.asyncio
async def test_edit_window_23h59m_vs_24h01m_and_admin_override(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _switch_persona(client, "admin")
    g_resp = await client.post(
        "/api/admin/games",
        json={"slug": "window-test", "name": "Window Test"},
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201
    game_id = g_resp.json()["id"]

    await _switch_persona(client, "alice")
    s_resp = await client.post(
        "/api/submissions",
        json={"game_id": game_id, "score": "50.00"},
        headers=CSRF_HEADERS,
    )
    assert s_resp.status_code == 201
    sub_id = UUID(s_resp.json()["id"])

    # Age submission to 23h59m -> self-edit still allowed
    res = await db_session.execute(select(ScoreSubmission).where(ScoreSubmission.id == sub_id))
    sub = res.scalar_one()
    sub.created_at = datetime.now(UTC) - timedelta(hours=23, minutes=59)
    await db_session.commit()

    ok_patch = await client.patch(
        f"/api/submissions/{sub_id}",
        json={"score": "55.00"},
        headers=CSRF_HEADERS,
    )
    assert ok_patch.status_code == 200
    assert Decimal(ok_patch.json()["score"]) == Decimal("55.00")

    # Age submission to 24h01m -> self-edit and self-delete forbidden
    res = await db_session.execute(select(ScoreSubmission).where(ScoreSubmission.id == sub_id))
    sub = res.scalar_one()
    sub.created_at = datetime.now(UTC) - timedelta(hours=24, minutes=1)
    await db_session.commit()

    denied_patch = await client.patch(
        f"/api/submissions/{sub_id}",
        json={"score": "60.00"},
        headers=CSRF_HEADERS,
    )
    assert denied_patch.status_code == 403
    denied_del = await client.delete(f"/api/submissions/{sub_id}", headers=CSRF_HEADERS)
    assert denied_del.status_code == 403

    # Admin can still edit and delete anytime
    await _switch_persona(client, "admin")
    admin_patch = await client.patch(
        f"/api/admin/submissions/{sub_id}",
        json={"score": "61.00"},
        headers=CSRF_HEADERS,
    )
    assert admin_patch.status_code == 200
    admin_del = await client.delete(f"/api/admin/submissions/{sub_id}", headers=CSRF_HEADERS)
    assert admin_del.status_code == 204


@pytest.mark.asyncio
async def test_mocked_oidc_callback_upserts_user_and_syncs_admin_group(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    state = "test-state-123"
    nonce = "test-nonce-456"
    verifier = "test-verifier-789"
    cookie_val = str(
        _serializer(settings, salt="rankd-oidc-state-v1").dumps(
            {"state": state, "nonce": nonce, "code_verifier": verifier}
        )
    )

    claims_to_return = OIDCUserClaims(
        sub="oidc-sub-999",
        username="jdoe",
        display_name="Jane Doe",
        email="jane@example.com",
        groups=("users", "leaderboard-admins"),
    )

    async def fake_exchange(
        self: OIDCClient,
        code: str,
        code_verifier: str,
        expected_nonce: str,
    ) -> OIDCUserClaims:
        assert code == "auth-code-1"
        assert code_verifier == verifier
        assert expected_nonce == nonce
        return claims_to_return

    monkeypatch.setattr(OIDCClient, "exchange_code_and_verify", fake_exchange)

    client.cookies.set(OIDC_STATE_COOKIE_NAME, cookie_val)
    resp = await client.get(
        f"/api/auth/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert resp.status_code == 302

    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "jdoe"
    assert me.json()["user"]["is_admin"] is True

    # Subsequent login with admin group revoked -> immediately demoted
    claims_to_return = OIDCUserClaims(
        sub="oidc-sub-999",
        username="jdoe",
        display_name="Jane Doe",
        email="jane@example.com",
        groups=("users",),
    )
    client.cookies.set(OIDC_STATE_COOKIE_NAME, cookie_val)
    resp2 = await client.get(
        f"/api/auth/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert resp2.status_code == 302

    me2 = await client.get("/api/auth/me")
    assert me2.json()["user"]["is_admin"] is False


def test_fail_closed_production_dev_auth_bypass_guard() -> None:
    bad_prod = Settings(
        app_env="production",
        dev_auth_bypass=True,
        auth_secret="x" * 40,
        auth_issuer="https://auth.example.com/application/o/rankd/",
        auth_client_id="cid",
        auth_client_secret="csec",
        auth_url="https://rankd.example.com",
    )
    with pytest.raises(RuntimeError, match="DEV_AUTH_BYPASS"):
        bad_prod.validate_startup_safety()

    bad_https_non_dev = Settings(
        app_env="test",
        dev_auth_bypass=True,
        auth_url="https://rankd.example.com",
    )
    with pytest.raises(RuntimeError, match="DEV_AUTH_BYPASS"):
        bad_https_non_dev.validate_startup_safety()


@pytest.mark.asyncio
async def test_full_leaderboard_and_moderation_flow(client: AsyncClient) -> None:
    await _switch_persona(client, "admin")
    users = (await client.get("/api/admin/users")).json()
    by_user = {u["username"]: u["id"] for u in users}

    # Create Squad Weighted Average game
    g_resp = await client.post(
        "/api/admin/games",
        json={
            "slug": "squad-test",
            "name": "Squad Test",
            "template_key": "squad_weighted",
            "score_direction": "DESC",
            "individual_strategy": "average",
            "teams_enabled": True,
            "team_strategy": "weighted_average",
            "config": {"decimals": 2, "score_unit": "pts"},
        },
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201
    game_id = g_resp.json()["id"]

    t_resp = await client.post(
        f"/api/admin/games/{game_id}/teams",
        json={"name": "Alpha"},
        headers=CSRF_HEADERS,
    )
    assert t_resp.status_code == 201
    team_id = t_resp.json()["id"]

    # Assign Alice (1.0), Bob (2.5), Carol (1.5, inactive)
    for uname, w in [("alice", "1.0"), ("bob", "2.5"), ("carol", "1.5")]:
        r = await client.put(
            f"/api/admin/teams/{team_id}/members",
            json={"user_id": by_user[uname], "weight": w},
            headers=CSRF_HEADERS,
        )
        assert r.status_code == 200

    # Alice submits 100 and 80 (avg 90), Bob submits 120
    await _switch_persona(client, "alice")
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "100"},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "80"},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201

    await _switch_persona(client, "bob")
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "120"},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201

    lb = (await client.get("/api/games/squad-test/leaderboard")).json()
    assert len(lb["teams"]) == 1
    assert Decimal(lb["teams"][0]["score"]) == Decimal("111.43")
    assert lb["teams"][0]["active_member_count"] == 2
    assert lb["teams"][0]["total_member_count"] == 3


@pytest.mark.asyncio
async def test_f01_spoofed_host_and_origin_rejected(client: AsyncClient) -> None:
    await _switch_persona(client, "admin")

    # Spoofed Host header rejected by TrustedHostMiddleware (400)
    r_spoof_host = await client.post(
        "/api/admin/games",
        json={"slug": "evil-host", "name": "Evil Host"},
        headers={**CSRF_HEADERS, "Host": "evil.example.com", "Origin": "https://evil.example.com"},
    )
    assert r_spoof_host.status_code == 400

    # Valid Host with mismatched Origin rejected by enforce_csrf (403)
    r_bad_origin = await client.post(
        "/api/admin/games",
        json={"slug": "bad-origin", "name": "Bad Origin"},
        headers={**CSRF_HEADERS, "Origin": "https://evil.example.com"},
    )
    assert r_bad_origin.status_code == 403

    # Valid Host with mismatched Referer (and no Origin) rejected (403)
    r_bad_referer = await client.post(
        "/api/admin/games",
        json={"slug": "bad-referer", "name": "Bad Referer"},
        headers={**CSRF_HEADERS, "Referer": "https://evil.example.com/attack"},
    )
    assert r_bad_referer.status_code == 403


@pytest.mark.asyncio
async def test_f02_oversized_body_and_strict_extra_data(client: AsyncClient) -> None:
    await _switch_persona(client, "admin")
    g_resp = await client.post(
        "/api/admin/games",
        json={
            "slug": "strict-extra",
            "name": "Strict Extra",
            "config": {
                "custom_fields": [
                    {"key": "map", "label": "Map", "field_type": "text", "required": True},
                    {"key": "kills", "label": "Kills", "field_type": "number", "required": False},
                ]
            },
        },
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201
    game_id = g_resp.json()["id"]

    await _switch_persona(client, "alice")

    # Oversized request body (> 64 KiB) -> 413
    huge_payload = '{"game_id":"' + game_id + '","score":"10","notes":"' + ("x" * 70_000) + '"}'
    r_big = await client.post(
        "/api/submissions",
        content=huge_payload.encode("utf-8"),
        headers={**CSRF_HEADERS, "Content-Type": "application/json"},
    )
    assert r_big.status_code == 413

    # Unknown extra_data key -> 422
    r_unknown = await client.post(
        "/api/submissions",
        json={
            "game_id": game_id,
            "score": "10",
            "extra_data": {"map": "Dust", "injected": "nope"},
        },
        headers=CSRF_HEADERS,
    )
    assert r_unknown.status_code == 422

    # Nested dict/list in extra_data -> 422
    r_nested = await client.post(
        "/api/submissions",
        json={
            "game_id": game_id,
            "score": "10",
            "extra_data": {"map": {"nested": True}},
        },
        headers=CSRF_HEADERS,
    )
    assert r_nested.status_code == 422

    # Non-numeric value in number custom field -> 422
    r_non_num = await client.post(
        "/api/submissions",
        json={
            "game_id": game_id,
            "score": "10",
            "extra_data": {"map": "Dust", "kills": "not-a-number"},
        },
        headers=CSRF_HEADERS,
    )
    assert r_non_num.status_code == 422

    # Valid extra_data -> 201
    r_ok = await client.post(
        "/api/submissions",
        json={
            "game_id": game_id,
            "score": "10",
            "extra_data": {"map": "Dust", "kills": "12"},
        },
        headers=CSRF_HEADERS,
    )
    assert r_ok.status_code == 201
    assert r_ok.json()["extra_data"] == {"map": "Dust", "kills": 12.0}


@pytest.mark.asyncio
async def test_f03_player_cannot_set_custom_submission_weight(client: AsyncClient) -> None:
    await _switch_persona(client, "admin")
    g_resp = await client.post(
        "/api/admin/games",
        json={"slug": "weight-lock", "name": "Weight Lock"},
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201
    game_id = g_resp.json()["id"]

    await _switch_persona(client, "alice")
    s_resp = await client.post(
        "/api/submissions",
        json={"game_id": game_id, "score": "100", "weight": "9999"},
        headers=CSRF_HEADERS,
    )
    assert s_resp.status_code == 201
    assert Decimal(s_resp.json()["weight"]) == Decimal("1.0000")
    sub_id = s_resp.json()["id"]

    # Admin can still update submission weight
    await _switch_persona(client, "admin")
    a_resp = await client.patch(
        f"/api/admin/submissions/{sub_id}",
        json={"weight": "2.5"},
        headers=CSRF_HEADERS,
    )
    assert a_resp.status_code == 200
    assert Decimal(a_resp.json()["weight"]) == Decimal("2.5000")


@pytest.mark.asyncio
async def test_f04_moderated_self_edit_resets_pending_and_archived_blocks_edits(
    client: AsyncClient,
) -> None:
    await _switch_persona(client, "admin")
    g_resp = await client.post(
        "/api/admin/games",
        json={
            "slug": "moderated-game",
            "name": "Moderated Game",
            "config": {"auto_approve": False, "edit_window_hours": 24},
        },
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201
    game_id = g_resp.json()["id"]

    # Alice submits -> pending
    await _switch_persona(client, "alice")
    s_resp = await client.post(
        "/api/submissions",
        json={"game_id": game_id, "score": "50", "notes": "initial"},
        headers=CSRF_HEADERS,
    )
    assert s_resp.status_code == 201
    assert s_resp.json()["status"] == "pending"
    sub_id = s_resp.json()["id"]

    # Admin approves submission
    await _switch_persona(client, "admin")
    approve_resp = await client.patch(
        f"/api/admin/submissions/{sub_id}",
        json={"status": "approved"},
        headers=CSRF_HEADERS,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"

    # Alice self-edits -> status resets back to pending, and clearing notes works
    await _switch_persona(client, "alice")
    edit_resp = await client.patch(
        f"/api/submissions/{sub_id}",
        json={"score": "999", "notes": None},
        headers=CSRF_HEADERS,
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["status"] == "pending"
    assert edit_resp.json()["notes"] is None

    # Admin archives the game
    await _switch_persona(client, "admin")
    arch_resp = await client.patch(
        f"/api/admin/games/{game_id}",
        json={"is_active": False},
        headers=CSRF_HEADERS,
    )
    assert arch_resp.status_code == 200

    # Alice can no longer edit or delete her submission on an archived game
    await _switch_persona(client, "alice")
    r_edit_arch = await client.patch(
        f"/api/submissions/{sub_id}",
        json={"score": "1000"},
        headers=CSRF_HEADERS,
    )
    assert r_edit_arch.status_code == 403
    r_del_arch = await client.delete(f"/api/submissions/{sub_id}", headers=CSRF_HEADERS)
    assert r_del_arch.status_code == 403


@pytest.mark.asyncio
async def test_f05_server_side_session_revocation_and_user_disablement(
    client: AsyncClient,
) -> None:
    alice = await _switch_persona(client, "alice")
    stolen_cookie = client.cookies.get(SESSION_COOKIE_NAME)
    assert stolen_cookie is not None

    # Logout invalidates session_version server-side
    logout_resp = await client.post("/api/auth/logout", headers=CSRF_HEADERS)
    assert logout_resp.status_code == 200
    assert logout_resp.json() == {"logout_url": None}

    # Replaying the stolen cookie is immediately rejected
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, stolen_cookie)
    me_after = await client.get("/api/auth/me")
    assert me_after.status_code == 200
    assert me_after.json()["user"] is None
    mine_after = await client.get("/api/submissions/mine")
    assert mine_after.status_code == 401

    # Fresh login works, then admin disables Alice -> immediate rejection
    client.cookies.clear()
    await _switch_persona(client, "alice")
    alice_fresh_cookie = client.cookies.get(SESSION_COOKIE_NAME)
    assert alice_fresh_cookie is not None

    await _switch_persona(client, "admin")
    disable_resp = await client.patch(
        f"/api/admin/users/{alice['id']}",
        json={"is_disabled": True},
        headers=CSRF_HEADERS,
    )
    assert disable_resp.status_code == 200
    assert disable_resp.json()["is_disabled"] is True

    # Replay Alice's active cookie -> 401
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, alice_fresh_cookie)
    assert (await client.get("/api/submissions/mine")).status_code == 401


@pytest.mark.asyncio
async def test_f06_out_of_range_decimal_and_extreme_date_return_422(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_TIMEZONE", "America/New_York")
    get_settings.cache_clear()
    try:
        await _switch_persona(client, "admin")
        g_resp = await client.post(
            "/api/admin/games",
            json={"slug": "bounds-test", "name": "Bounds Test"},
            headers=CSRF_HEADERS,
        )
        assert g_resp.status_code == 201
        game_id = g_resp.json()["id"]

        await _switch_persona(client, "alice")

        for bad_score in ("1e20", "NaN", "Infinity", "1.12345"):
            r_bad = await client.post(
                "/api/submissions",
                json={"game_id": game_id, "score": bad_score},
                headers=CSRF_HEADERS,
            )
            assert r_bad.status_code == 422

        r_old_date = await client.post(
            "/api/submissions",
            json={
                "game_id": game_id,
                "score": "10",
                "played_at": "0001-01-01T00:00:00Z",
            },
            headers=CSRF_HEADERS,
        )
        assert r_old_date.status_code == 422
    finally:
        monkeypatch.delenv("APP_TIMEZONE", raising=False)
        get_settings.cache_clear()


def test_f07_dev_auth_bypass_rejected_on_non_localhost_even_in_development() -> None:
    bad_dev = Settings(
        app_env="development",
        dev_auth_bypass=True,
        auth_url="https://rankd.example.com",
    )
    with pytest.raises(RuntimeError, match="DEV_AUTH_BYPASS"):
        bad_dev.validate_startup_safety()

    bad_lan_dev = Settings(
        app_env="development",
        dev_auth_bypass=True,
        auth_url="http://192.168.1.10:8000",
    )
    with pytest.raises(RuntimeError, match="DEV_AUTH_BYPASS"):
        bad_lan_dev.validate_startup_safety()

    ok_local_dev = Settings(
        app_env="development",
        dev_auth_bypass=True,
        auth_url="http://localhost:8000",
    )
    ok_local_dev.validate_startup_safety()


@pytest.mark.asyncio
async def test_f09_concurrent_oidc_upserts_username_collision_and_multitab_state(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()

    async def fake_exchange(
        self: OIDCClient,
        code: str,
        code_verifier: str,
        expected_nonce: str,
    ) -> OIDCUserClaims:
        if code == "code-a":
            return OIDCUserClaims(
                sub="sub-concurrent-1",
                username="sharedname",
                display_name="User A",
                email="a@example.com",
                groups=("users",),
            )
        return OIDCUserClaims(
            sub="sub-concurrent-2",
            username="sharedname",
            display_name="User B",
            email="b@example.com",
            groups=("users",),
        )

    monkeypatch.setattr(OIDCClient, "exchange_code_and_verify", fake_exchange)

    # Multi-tab OIDC state cookie holding two distinct login states
    multi_state_cookie = str(
        _serializer(settings, salt="rankd-oidc-state-v1").dumps(
            [
                {"state": "tab-1-state", "nonce": "n1", "code_verifier": "v1"},
                {"state": "tab-2-state", "nonce": "n2", "code_verifier": "v2"},
            ]
        )
    )

    # Tab 1 completes callback -> succeeds and keeps tab-2 state alive
    client.cookies.set(OIDC_STATE_COOKIE_NAME, multi_state_cookie)
    r1 = await client.get(
        "/api/auth/callback?code=code-a&state=tab-1-state",
        follow_redirects=False,
    )
    assert r1.status_code == 302

    # Replaying tab-1 state fails (consumed) -> redirects safely with invalid_state
    r1_replay = await client.get(
        "/api/auth/callback?code=code-a&state=tab-1-state",
        follow_redirects=False,
    )
    assert r1_replay.status_code == 302
    assert r1_replay.headers["location"].endswith("/?auth_error=invalid_state")

    # Tab 2 still completes callback with the same username -> disambiguated without 500
    r2 = await client.get(
        "/api/auth/callback?code=code-b&state=tab-2-state",
        follow_redirects=False,
    )
    assert r2.status_code == 302
    me_b = (await client.get("/api/auth/me")).json()["user"]
    assert me_b["username"].startswith("sharedname-")

    # Concurrent callbacks for the same oidc_sub succeed cleanly
    single_cookie = str(
        _serializer(settings, salt="rankd-oidc-state-v1").dumps(
            [{"state": "race-state", "nonce": "n1", "code_verifier": "v1"}]
        )
    )
    app = create_app()
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as c1,
        AsyncClient(transport=transport, base_url="http://testserver") as c2,
    ):
        c1.cookies.set(OIDC_STATE_COOKIE_NAME, single_cookie)
        c2.cookies.set(OIDC_STATE_COOKIE_NAME, single_cookie)
        res_a, res_b = await asyncio.gather(
            c1.get("/api/auth/callback?code=code-a&state=race-state", follow_redirects=False),
            c2.get("/api/auth/callback?code=code-a&state=race-state", follow_redirects=False),
        )
        assert res_a.status_code == 302
        assert res_b.status_code == 302


@pytest.mark.asyncio
async def test_f10_security_headers_inactive_game_visibility_and_prod_docs(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    health = await client.get("/api/health")
    assert health.status_code == 200
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in (health.headers.get("Content-Security-Policy") or "")

    # Create an inactive game as admin
    await _switch_persona(client, "admin")
    g_resp = await client.post(
        "/api/admin/games",
        json={"slug": "hidden-game", "name": "Hidden Game", "is_active": False},
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201

    # Admin can still view inactive game and its leaderboard
    assert (await client.get("/api/games/hidden-game")).status_code == 200
    assert (await client.get("/api/games/hidden-game/leaderboard")).status_code == 200

    # Non-admin receives 404 on inactive game slug and leaderboard
    await _switch_persona(client, "alice")
    assert (await client.get("/api/games/hidden-game")).status_code == 404
    assert (await client.get("/api/games/hidden-game/leaderboard")).status_code == 404

    # Production mode disables /docs, /redoc, /openapi.json and redacts health migration_head
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEV_AUTH_BYPASS", "false")
    monkeypatch.setenv("AUTH_URL", "https://rankd.example.com")
    monkeypatch.setenv("AUTH_SECRET", "p" * 40)
    monkeypatch.setenv("AUTH_ISSUER", "https://auth.example.com/application/o/rankd/")
    monkeypatch.setenv("AUTH_CLIENT_ID", "cid")
    monkeypatch.setenv("AUTH_CLIENT_SECRET", "csec")
    get_settings.cache_clear()
    reset_health_cache()
    try:
        prod_app = create_app()
        assert prod_app.docs_url is None
        assert prod_app.redoc_url is None
        assert prod_app.openapi_url is None

        transport = ASGITransport(app=prod_app)
        async with AsyncClient(transport=transport, base_url="https://rankd.example.com") as pc:
            assert (await pc.get("/docs")).status_code == 404
            assert (await pc.get("/openapi.json")).status_code == 404
            prod_health = await pc.get("/api/health")
            assert prod_health.status_code == 200
            assert prod_health.json()["migration_head"] == "redacted"
            assert "Strict-Transport-Security" in prod_health.headers
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.setenv("DEV_AUTH_BYPASS", "true")
        monkeypatch.setenv("AUTH_URL", "http://testserver")
        get_settings.cache_clear()
        reset_health_cache()


@pytest.mark.asyncio
async def test_unauthenticated_read_endpoints_return_401(client: AsyncClient) -> None:
    await _switch_persona(client, "admin")
    g_resp = await client.post(
        "/api/admin/games",
        json={"slug": "auth-read-game", "name": "Auth Read Game"},
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201

    client.cookies.clear()
    assert (await client.get("/api/games")).status_code == 401
    assert (await client.get("/api/games/auth-read-game")).status_code == 401
    assert (await client.get("/api/games/auth-read-game/leaderboard")).status_code == 401
    assert (await client.get("/api/game-templates")).status_code == 401


@pytest.mark.asyncio
async def test_submission_rate_limit_enforced(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SUBMISSION_RATE_LIMIT_PER_MINUTE", "3")
    get_settings.cache_clear()
    try:
        await _switch_persona(client, "admin")
        g_resp = await client.post(
            "/api/admin/games",
            json={"slug": "rate-limit-game", "name": "Rate Limit Game"},
            headers=CSRF_HEADERS,
        )
        assert g_resp.status_code == 201
        game_id = g_resp.json()["id"]

        await _switch_persona(client, "alice")
        for i in range(3):
            ok = await client.post(
                "/api/submissions",
                json={"game_id": game_id, "score": str(10 + i)},
                headers=CSRF_HEADERS,
            )
            assert ok.status_code == 201

        limited = await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "99"},
            headers=CSRF_HEADERS,
        )
        assert limited.status_code == 429
        assert limited.headers.get("Retry-After") == "60"

        # Rate limit is per-user: Bob can still submit
        await _switch_persona(client, "bob")
        bob_ok = await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "50"},
            headers=CSRF_HEADERS,
        )
        assert bob_ok.status_code == 201
    finally:
        monkeypatch.delenv("SUBMISSION_RATE_LIMIT_PER_MINUTE", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_is_admin_managed_by_oidc_when_oidc_active(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _switch_persona(client, "admin")
    users = (await client.get("/api/admin/users")).json()
    alice_id = next(u["id"] for u in users if u["username"] == "alice")

    monkeypatch.setenv("DEV_AUTH_BYPASS", "false")
    get_settings.cache_clear()
    try:
        # Mutating is_admin is rejected when OIDC is active
        denied = await client.patch(
            f"/api/admin/users/{alice_id}",
            json={"is_admin": True},
            headers=CSRF_HEADERS,
        )
        assert denied.status_code == 400
        assert "identity provider" in denied.json()["detail"]

        # Local overrides (is_disabled, revoke_sessions) still work
        ok = await client.patch(
            f"/api/admin/users/{alice_id}",
            json={"is_disabled": True, "revoke_sessions": True},
            headers=CSRF_HEADERS,
        )
        assert ok.status_code == 200
        assert ok.json()["is_disabled"] is True
    finally:
        monkeypatch.setenv("DEV_AUTH_BYPASS", "true")
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_leaderboard_respects_max_submissions_limit(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LEADERBOARD_MAX_SUBMISSIONS", "2")
    get_settings.cache_clear()
    try:
        await _switch_persona(client, "admin")
        g_resp = await client.post(
            "/api/admin/games",
            json={
                "slug": "bounded-lb",
                "name": "Bounded LB",
                "individual_strategy": "sum",
                "teams_enabled": False,
            },
            headers=CSRF_HEADERS,
        )
        assert g_resp.status_code == 201
        game_id = g_resp.json()["id"]

        await _switch_persona(client, "alice")
        now = datetime.now(UTC)
        for offset_min, score in [(30, "10"), (20, "20"), (10, "30")]:
            r = await client.post(
                "/api/submissions",
                json={
                    "game_id": game_id,
                    "score": score,
                    "played_at": (now - timedelta(minutes=offset_min)).isoformat(),
                },
                headers=CSRF_HEADERS,
            )
            assert r.status_code == 201

        lb = (await client.get("/api/games/bounded-lb/leaderboard")).json()
        assert len(lb["individuals"]) == 1
        assert lb["individuals"][0]["submission_count"] == 2
        # Most recent 2 submissions (30 + 20 = 50), oldest (10) excluded by ceiling
        assert Decimal(lb["individuals"][0]["score"]) == Decimal("50.00")
    finally:
        monkeypatch.delenv("LEADERBOARD_MAX_SUBMISSIONS", raising=False)
        get_settings.cache_clear()


def test_v030_sanitize_next_path_open_redirect_fuzzing() -> None:
    assert sanitize_next_path(None) == "/"
    assert sanitize_next_path("") == "/"
    assert sanitize_next_path("/submit") == "/submit"
    assert sanitize_next_path("/games/squad-cup?tab=teams") == "/games/squad-cup?tab=teams"

    for malicious in (
        "https://evil.com",
        "http://evil.com/submit",
        "//evil.com",
        "///evil.com",
        "/\\evil.com",
        "/submit\\evil",
        "/submit\r\nSet-Cookie: a=b",
        "/submit\x00evil",
        "/submit\x7fevil",
        "/api",
        "/api/auth/logout",
        "/" + ("a" * 513),
        "javascript:alert(1)",
    ):
        assert sanitize_next_path(malicious) == "/", f"Failed to reject {malicious!r}"


@pytest.mark.asyncio
async def test_v030_oidc_next_path_error_handling_and_discovery_failure(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_ISSUER", "https://auth.example.com/application/o/rankd/")
    monkeypatch.setenv("AUTH_CLIENT_ID", "rankd-client")
    get_settings.cache_clear()
    try:
        me = await client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["oidc_configured"] is True
        assert me.headers.get("Cache-Control") == "no-store"

        async def fake_authorize_url(
            self: OIDCClient,
            *,
            state: str,
            nonce: str,
            code_challenge: str,
        ) -> str:
            return f"https://auth.example.com/authorize?state={state}"

        async def fake_exchange(
            self: OIDCClient,
            code: str,
            code_verifier: str,
            expected_nonce: str,
        ) -> OIDCUserClaims:
            if code == "bad-code":
                raise RuntimeError("invalid grant")
            return OIDCUserClaims(
                sub="sub-next-test",
                username="nextuser",
                display_name="Next User",
                email="next@example.com",
                groups=("users",),
            )

        monkeypatch.setattr(OIDCClient, "build_authorize_url", fake_authorize_url)
        monkeypatch.setattr(OIDCClient, "exchange_code_and_verify", fake_exchange)

        # 1. Valid next path is preserved through OIDC state cookie
        login_resp = await client.get("/api/auth/login?next=/submit", follow_redirects=False)
        assert login_resp.status_code == 302
        state_val = login_resp.headers["location"].split("state=")[1]

        cb_resp = await client.get(
            f"/api/auth/callback?code=good-code&state={state_val}",
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert cb_resp.headers["location"] == "http://testserver/submit"

        # 2. Malicious next path is sanitized back to /
        evil_login = await client.get(
            "/api/auth/login?next=https://evil.com/phish", follow_redirects=False
        )
        evil_state = evil_login.headers["location"].split("state=")[1]
        evil_cb = await client.get(
            f"/api/auth/callback?code=good-code&state={evil_state}",
            follow_redirects=False,
        )
        assert evil_cb.status_code == 302
        assert evil_cb.headers["location"] == "http://testserver/"

        # 3. IdP access_denied consumes state cookie and redirects to allowlisted error
        deny_login = await client.get("/api/auth/login?next=/admin", follow_redirects=False)
        deny_state = deny_login.headers["location"].split("state=")[1]
        deny_cb = await client.get(
            f"/api/auth/callback?error=access_denied&error_description=<script>alert(1)</script>&state={deny_state}",
            follow_redirects=False,
        )
        assert deny_cb.status_code == 302
        assert deny_cb.headers["location"] == "http://testserver/?auth_error=oidc_denied"
        # Replaying the consumed state fails with invalid_state
        deny_replay = await client.get(
            f"/api/auth/callback?code=good-code&state={deny_state}",
            follow_redirects=False,
        )
        assert deny_replay.status_code == 302
        assert deny_replay.headers["location"] == "http://testserver/?auth_error=invalid_state"

        # 4. Token exchange error redirects to oidc_failed
        fail_login = await client.get("/api/auth/login", follow_redirects=False)
        fail_state = fail_login.headers["location"].split("state=")[1]
        fail_cb = await client.get(
            f"/api/auth/callback?code=bad-code&state={fail_state}",
            follow_redirects=False,
        )
        assert fail_cb.status_code == 302
        assert fail_cb.headers["location"] == "http://testserver/?auth_error=oidc_failed"

        # 5. Discovery HTTP error returns 503 cleanly
        async def broken_authorize_url(
            self: OIDCClient,
            *,
            state: str,
            nonce: str,
            code_challenge: str,
        ) -> str:
            raise httpx.ConnectError("OIDC unreachable")

        monkeypatch.setattr(OIDCClient, "build_authorize_url", broken_authorize_url)
        down_resp = await client.get("/api/auth/login", follow_redirects=False)
        assert down_resp.status_code == 503
    finally:
        monkeypatch.delenv("AUTH_ISSUER", raising=False)
        monkeypatch.delenv("AUTH_CLIENT_ID", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_v030_daily_default_timeframe_and_cache_control(client: AsyncClient) -> None:
    await _switch_persona(client, "admin")
    g_resp = await client.post(
        "/api/admin/games",
        json={"slug": "daily-game", "name": "Daily Game", "teams_enabled": False},
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201
    game_id = g_resp.json()["id"]

    await _switch_persona(client, "alice")
    now = datetime.now(UTC)
    yesterday = now - timedelta(days=1, hours=1)
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "100", "played_at": now.isoformat()},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "500", "played_at": yesterday.isoformat()},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201

    # Default timeframe is "day": only today's 100 is included
    lb_default_resp = await client.get("/api/games/daily-game/leaderboard")
    assert lb_default_resp.status_code == 200
    assert lb_default_resp.headers.get("Cache-Control") == "no-store"
    lb_default = lb_default_resp.json()
    assert lb_default["timeframe"] == "day"
    assert lb_default["individuals"][0]["submission_count"] == 1
    assert Decimal(lb_default["individuals"][0]["score"]) == Decimal("100.00")

    # Explicit timeframe=all includes both (average 300.00)
    lb_all = (await client.get("/api/games/daily-game/leaderboard?timeframe=all")).json()
    assert lb_all["timeframe"] == "all"
    assert lb_all["individuals"][0]["submission_count"] == 2
    assert Decimal(lb_all["individuals"][0]["score"]) == Decimal("300.00")


@pytest.mark.asyncio
async def test_v030_optional_weights_guardrails_and_decimal_validation(
    client: AsyncClient,
) -> None:
    await _switch_persona(client, "admin")
    users = (await client.get("/api/admin/users")).json()
    alice_id = next(u["id"] for u in users if u["username"] == "alice")

    # Default game uses unweighted_average
    g_resp = await client.post(
        "/api/admin/games",
        json={"slug": "unweighted-default", "name": "Unweighted Default"},
        headers=CSRF_HEADERS,
    )
    assert g_resp.status_code == 201
    assert g_resp.json()["team_strategy"] == "unweighted_average"
    game_id = g_resp.json()["id"]

    t_resp = await client.post(
        f"/api/admin/games/{game_id}/teams",
        json={"name": "Squad One"},
        headers=CSRF_HEADERS,
    )
    assert t_resp.status_code == 201
    team_id = t_resp.json()["id"]

    # Assigning member with weight omitted / None defaults to 1.0000
    assign_ok = await client.put(
        f"/api/admin/teams/{team_id}/members",
        json={"user_id": alice_id},
        headers=CSRF_HEADERS,
    )
    assert assign_ok.status_code == 200
    assert Decimal(assign_ok.json()["weight"]) == Decimal("1.0000")
    member_id = assign_ok.json()["id"]

    # Reject non-1.0 weights on unweighted games (assign + patch)
    assign_custom = await client.put(
        f"/api/admin/teams/{team_id}/members",
        json={"user_id": alice_id, "weight": "2.5"},
        headers=CSRF_HEADERS,
    )
    assert assign_custom.status_code == 422

    patch_custom = await client.patch(
        f"/api/admin/team-members/{member_id}",
        json={"weight": "2.5"},
        headers=CSRF_HEADERS,
    )
    assert patch_custom.status_code == 422

    # Enable weighted scoring -> custom weights allowed
    enable_w = await client.patch(
        f"/api/admin/games/{game_id}",
        json={"team_strategy": "weighted_average"},
        headers=CSRF_HEADERS,
    )
    assert enable_w.status_code == 200

    patch_ok = await client.patch(
        f"/api/admin/team-members/{member_id}",
        json={"weight": "2.5"},
        headers=CSRF_HEADERS,
    )
    assert patch_ok.status_code == 200
    assert Decimal(patch_ok.json()["weight"]) == Decimal("2.5000")

    # Sub-precision / out-of-range / non-finite weights return 422 instead of 500
    for bad_weight in ("0.00001", "0", "-1", "NaN", "Infinity", "1000000"):
        r_assign = await client.put(
            f"/api/admin/teams/{team_id}/members",
            json={"user_id": alice_id, "weight": bad_weight},
            headers=CSRF_HEADERS,
        )
        assert r_assign.status_code == 422, f"Expected 422 for assign weight={bad_weight}"
        r_patch = await client.patch(
            f"/api/admin/team-members/{member_id}",
            json={"weight": bad_weight},
            headers=CSRF_HEADERS,
        )
        assert r_patch.status_code == 422, f"Expected 422 for patch weight={bad_weight}"

    # Submission weight validation also returns 422 for sub-precision / NaN
    await _switch_persona(client, "alice")
    sub = (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "42"},
            headers=CSRF_HEADERS,
        )
    ).json()
    await _switch_persona(client, "admin")
    for bad_weight in ("0.00001", "NaN", "0"):
        r_sub_w = await client.patch(
            f"/api/admin/submissions/{sub['id']}",
            json={"weight": bad_weight},
            headers=CSRF_HEADERS,
        )
        assert r_sub_w.status_code == 422, f"Expected 422 for sub weight={bad_weight}"


@pytest.mark.asyncio
async def test_oidc_rp_initiated_logout_and_id_token_hint(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEV_AUTH_BYPASS", "false")
    monkeypatch.setenv("AUTH_ISSUER", "https://auth.example.com/application/o/rankd/")
    monkeypatch.setenv("AUTH_CLIENT_ID", "rankd-client")
    get_settings.cache_clear()
    try:

        async def fake_discovery(
            self: OIDCClient,
            *,
            force_refresh: bool = False,
        ) -> dict[str, Any]:
            return {
                "authorization_endpoint": "https://auth.example.com/application/o/authorize/",
                "token_endpoint": "https://auth.example.com/application/o/token/",
                "jwks_uri": "https://auth.example.com/application/o/rankd/jwks/",
                "issuer": "https://auth.example.com/application/o/rankd/",
                "end_session_endpoint": "https://auth.example.com/application/o/rankd/end-session/",
            }

        async def fake_exchange(
            self: OIDCClient,
            code: str,
            code_verifier: str,
            expected_nonce: str,
        ) -> OIDCUserClaims:
            return OIDCUserClaims(
                sub="sub-logout-test",
                username="logoutuser",
                display_name="Logout User",
                email="logout@example.com",
                groups=("users",),
                id_token="fake.id.token.value",
            )

        monkeypatch.setattr(OIDCClient, "get_discovery", fake_discovery)
        monkeypatch.setattr(OIDCClient, "exchange_code_and_verify", fake_exchange)

        login_resp = await client.get("/api/auth/login", follow_redirects=False)
        assert login_resp.status_code == 302
        state_val = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]

        cb_resp = await client.get(
            f"/api/auth/callback?code=good-code&state={state_val}",
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert any(
            f"{ID_TOKEN_COOKIE_NAME}=fake.id.token.value" in header
            and "Path=/api/auth/logout" in header
            for header in cb_resp.headers.get_list("set-cookie")
        )

        # Logout revokes Rankd session and returns IdP end_session_endpoint with id_token_hint
        logout_resp = await client.post("/api/auth/logout", headers=CSRF_HEADERS)
        assert logout_resp.status_code == 200
        logout_url = logout_resp.json()["logout_url"]
        assert logout_url is not None
        parsed_logout = urlparse(logout_url)
        assert parsed_logout.scheme == "https"
        assert parsed_logout.netloc == "auth.example.com"
        assert parsed_logout.path == "/application/o/rankd/end-session/"
        params = parse_qs(parsed_logout.query)
        assert params["client_id"] == ["rankd-client"]
        assert params["post_logout_redirect_uri"] == ["http://testserver/"]
        assert params["id_token_hint"] == ["fake.id.token.value"]

        # Local session is cleared
        me_after = await client.get("/api/auth/me")
        assert me_after.status_code == 200
        assert me_after.json()["user"] is None

        # If discovery is unreachable during logout, local logout still succeeds cleanly
        async def broken_discovery(
            self: OIDCClient,
            *,
            force_refresh: bool = False,
        ) -> dict[str, Any]:
            raise httpx.ConnectError("IdP unreachable")

        monkeypatch.setattr(OIDCClient, "get_discovery", broken_discovery)
        fallback_logout = await client.post("/api/auth/logout", headers=CSRF_HEADERS)
        assert fallback_logout.status_code == 200
        assert fallback_logout.json() == {"logout_url": None}
    finally:
        monkeypatch.setenv("DEV_AUTH_BYPASS", "true")
        monkeypatch.delenv("AUTH_ISSUER", raising=False)
        monkeypatch.delenv("AUTH_CLIENT_ID", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_oidc_spa_forces_server_side_redirect_when_unauthenticated(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "index.html").write_text("<html><body><div id='root'></div></body></html>")
    (tmp_path / "favicon.ico").write_bytes(b"icon")

    monkeypatch.setenv("DEV_AUTH_BYPASS", "false")
    monkeypatch.setenv("AUTH_ISSUER", "https://auth.example.com/application/o/rankd/")
    monkeypatch.setenv("AUTH_CLIENT_ID", "rankd-client")
    get_settings.cache_clear()
    try:

        async def fake_discovery(
            self: OIDCClient,
            *,
            force_refresh: bool = False,
        ) -> dict[str, Any]:
            return {
                "authorization_endpoint": "https://auth.example.com/application/o/authorize/",
                "token_endpoint": "https://auth.example.com/application/o/token/",
                "jwks_uri": "https://auth.example.com/application/o/rankd/jwks/",
                "issuer": "https://auth.example.com/application/o/rankd/",
            }

        async def fake_exchange(
            self: OIDCClient,
            code: str,
            code_verifier: str,
            expected_nonce: str,
        ) -> OIDCUserClaims:
            return OIDCUserClaims(
                sub="sub-spa-gate",
                username="spagate",
                display_name="SPA Gate",
                email="spa@example.com",
                groups=("users",),
            )

        monkeypatch.setattr(OIDCClient, "get_discovery", fake_discovery)
        monkeypatch.setattr(OIDCClient, "exchange_code_and_verify", fake_exchange)

        app = create_app(static_dir=tmp_path)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as ac:
            # 1. Unauthenticated root redirects directly to /api/auth/login
            root_resp = await ac.get("/", follow_redirects=False)
            assert root_resp.status_code == 302
            assert root_resp.headers["location"] == "/api/auth/login?next=%2F"
            assert root_resp.headers.get("cache-control") == "no-store"

            # 2. Deep links preserve path + query in next
            deep_resp = await ac.get("/submit?game=chess", follow_redirects=False)
            assert deep_resp.status_code == 302
            assert deep_resp.headers["location"] == "/api/auth/login?next=%2Fsubmit%3Fgame%3Dchess"

            # 3. auth_error renders the SPA so the user sees the error without a redirect loop
            err_resp = await ac.get("/?auth_error=oidc_denied", follow_redirects=False)
            assert err_resp.status_code == 200
            assert "<div id='root'></div>" in err_resp.text

            # 4. Non-HTML static files are served directly without OIDC redirect
            fav_resp = await ac.get("/favicon.ico", follow_redirects=False)
            assert fav_resp.status_code == 200
            assert fav_resp.content == b"icon"

            # 5. Once authenticated via OIDC, root serves the SPA normally
            login_resp = await ac.get("/api/auth/login?next=%2F", follow_redirects=False)
            state_val = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]
            cb_resp = await ac.get(
                f"/api/auth/callback?code=good-code&state={state_val}",
                follow_redirects=False,
            )
            assert cb_resp.status_code == 302

            authed_root = await ac.get("/", follow_redirects=False)
            assert authed_root.status_code == 200
            assert "<div id='root'></div>" in authed_root.text
    finally:
        monkeypatch.setenv("DEV_AUTH_BYPASS", "true")
        monkeypatch.delenv("AUTH_ISSUER", raising=False)
        monkeypatch.delenv("AUTH_CLIENT_ID", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_admin_edit_game_settings_slug_and_recalculation(client: AsyncClient) -> None:
    await _switch_persona(client, "admin")

    # Create two games so we can verify slug uniqueness conflict handling on edit
    g1_resp = await client.post(
        "/api/admin/games",
        json={
            "slug": "sprint-original",
            "name": "Sprint Original",
            "description": "Initial description",
            "score_direction": "DESC",
            "individual_strategy": "average",
            "teams_enabled": True,
            "team_strategy": "unweighted_average",
            "config": {
                "score_unit": "pts",
                "decimals": 2,
                "min_score": 0,
                "max_score": 100,
                "min_submissions_per_player": 1,
                "min_active_members_per_team": 1,
                "exclude_inactive_members": True,
                "team_attribution_mode": "current_roster",
                "edit_window_hours": 24,
                "auto_approve": True,
                "require_notes": False,
                "max_submissions_per_day": None,
                "elo_enabled": False,
                "elo_initial_rating": 1200,
                "elo_k_factor": 32,
                "custom_fields": [],
            },
        },
        headers=CSRF_HEADERS,
    )
    assert g1_resp.status_code == 201
    game_id = g1_resp.json()["id"]

    g2_resp = await client.post(
        "/api/admin/games",
        json={"slug": "taken-slug", "name": "Other Game"},
        headers=CSRF_HEADERS,
    )
    assert g2_resp.status_code == 201

    # Submit scores from alice (10) and bob (50)
    await _switch_persona(client, "alice")
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "10"},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201

    await _switch_persona(client, "bob")
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "50"},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201

    # Initially DESC -> bob (#1) beats alice (#2)
    lb_before = await client.get("/api/games/sprint-original/leaderboard?timeframe=all")
    assert lb_before.status_code == 200
    assert lb_before.json()["individuals"][0]["username"] == "bob"

    # Admin tries to rename slug to an already-taken slug -> 409 Conflict
    await _switch_persona(client, "admin")
    conflict_resp = await client.patch(
        f"/api/admin/games/{game_id}",
        json={"slug": "taken-slug"},
        headers=CSRF_HEADERS,
    )
    assert conflict_resp.status_code == 409

    # Admin edits all game settings including slug, direction (ASC), Elo, bounds & custom fields
    patch_resp = await client.patch(
        f"/api/admin/games/{game_id}",
        json={
            "slug": "sprint-renamed",
            "name": "Sprint Renamed",
            "description": "Updated rules",
            "score_direction": "ASC",
            "individual_strategy": "best",
            "teams_enabled": False,
            "team_strategy": "sum",
            "config": {
                "score_unit": "sec",
                "decimals": 1,
                "min_score": 1,
                "max_score": 500,
                "min_submissions_per_player": 1,
                "min_active_members_per_team": 1,
                "exclude_inactive_members": False,
                "team_attribution_mode": "submission_snapshot",
                "edit_window_hours": 12,
                "auto_approve": False,
                "require_notes": True,
                "max_submissions_per_day": 3,
                "elo_enabled": True,
                "elo_initial_rating": 1500,
                "elo_k_factor": 24,
                "custom_fields": [
                    {
                        "key": "track",
                        "label": "Track",
                        "field_type": "select",
                        "required": True,
                        "options": ["Circuit A", "Circuit B"],
                    }
                ],
            },
        },
        headers=CSRF_HEADERS,
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["slug"] == "sprint-renamed"
    assert updated["name"] == "Sprint Renamed"
    assert updated["score_direction"] == "ASC"
    assert updated["individual_strategy"] == "best"
    assert updated["teams_enabled"] is False
    assert updated["config"]["score_unit"] == "sec"
    assert updated["config"]["decimals"] == 1
    assert updated["config"]["elo_enabled"] is True
    assert updated["config"]["elo_initial_rating"] == 1500
    assert updated["config"]["elo_k_factor"] == 24
    assert updated["config"]["max_submissions_per_day"] == 3
    assert len(updated["config"]["custom_fields"]) == 1

    # Old slug 404s, new slug recalculates dynamically with ASC -> alice (10) now beats bob (50)
    old_slug_resp = await client.get("/api/games/sprint-original/leaderboard?timeframe=all")
    assert old_slug_resp.status_code == 404
    lb_after = await client.get("/api/games/sprint-renamed/leaderboard?timeframe=all")
    assert lb_after.status_code == 200
    assert lb_after.json()["individuals"][0]["username"] == "alice"

    # Elo endpoint now works on the updated slug with new initial rating and K-factor
    elo_after = await client.get("/api/games/sprint-renamed/elo")
    assert elo_after.status_code == 200
    assert elo_after.json()["initial_rating"] == 1500
    assert elo_after.json()["k_factor"] == 24
    assert elo_after.json()["individuals"][0]["username"] == "alice"
