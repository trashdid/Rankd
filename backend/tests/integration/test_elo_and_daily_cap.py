from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from httpx import AsyncClient

CSRF_HEADERS = {"X-Requested-With": "Rankd"}


async def _switch(client: AsyncClient, username: str) -> dict[str, Any]:
    users = (await client.get("/api/auth/dev-users")).json()
    target = next(u for u in users if u["username"] == username)
    resp = await client.post(
        "/api/auth/dev-switch",
        json={"user_id": target["id"]},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    return cast(dict[str, Any], target)


@pytest.mark.asyncio
async def test_elo_endpoint_and_daily_submission_cap(client: AsyncClient) -> None:
    admin = await _switch(client, "admin")
    users = (await client.get("/api/auth/dev-users")).json()
    alice = next(u for u in users if u["username"] == "alice")
    bob = next(u for u in users if u["username"] == "bob")

    # Create a Krillion game using daily_challenge_elo settings (1/day + Elo)
    game_resp = await client.post(
        "/api/admin/games",
        json={
            "slug": "krillion",
            "name": "Krillion",
            "description": "Daily Krillion leaderboard",
            "template_key": "daily_challenge_elo",
            "score_direction": "DESC",
            "individual_strategy": "best",
            "teams_enabled": True,
            "team_strategy": "unweighted_average",
            "config": {
                "score_unit": "pts",
                "decimals": 0,
                "min_score": 0,
                "max_submissions_per_day": 1,
                "elo_enabled": True,
                "elo_initial_rating": 1200,
                "elo_k_factor": 32,
            },
        },
        headers=CSRF_HEADERS,
    )
    assert game_resp.status_code == 201
    game_id = game_resp.json()["id"]

    # Create two teams and assign members
    t_alpha = (
        await client.post(
            f"/api/admin/games/{game_id}/teams",
            json={"name": "Alpha"},
            headers=CSRF_HEADERS,
        )
    ).json()
    t_beta = (
        await client.post(
            f"/api/admin/games/{game_id}/teams",
            json={"name": "Beta"},
            headers=CSRF_HEADERS,
        )
    ).json()

    await client.put(
        f"/api/admin/teams/{t_alpha['id']}/members",
        json={"user_id": alice["id"]},
        headers=CSRF_HEADERS,
    )
    await client.put(
        f"/api/admin/teams/{t_beta['id']}/members",
        json={"user_id": bob["id"]},
        headers=CSRF_HEADERS,
    )
    await client.put(
        f"/api/admin/teams/{t_beta['id']}/members",
        json={"user_id": admin["id"]},
        headers=CSRF_HEADERS,
    )

    now = datetime.now(UTC)
    yesterday = now - timedelta(days=1)

    # Alice submits yesterday and today
    await _switch(client, "alice")
    s1 = await client.post(
        "/api/submissions",
        json={"game_id": game_id, "score": "950", "played_at": yesterday.isoformat()},
        headers=CSRF_HEADERS,
    )
    assert s1.status_code == 201

    # Second submission on the same day is rejected by max_submissions_per_day=1
    s1_dup = await client.post(
        "/api/submissions",
        json={"game_id": game_id, "score": "999", "played_at": yesterday.isoformat()},
        headers=CSRF_HEADERS,
    )
    assert s1_dup.status_code == 422
    assert "1 score per day" in s1_dup.json()["detail"]

    # Editing the existing submission on the same day still works
    s1_edit = await client.patch(
        f"/api/submissions/{s1.json()['id']}",
        json={"score": "960"},
        headers=CSRF_HEADERS,
    )
    assert s1_edit.status_code == 200

    # Submitting on a different day (today) succeeds
    s2 = await client.post(
        "/api/submissions",
        json={"game_id": game_id, "score": "880", "played_at": now.isoformat()},
        headers=CSRF_HEADERS,
    )
    assert s2.status_code == 201

    # Bob submits yesterday and today (lower scores than Alice)
    await _switch(client, "bob")
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "700", "played_at": yesterday.isoformat()},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/submissions",
            json={"game_id": game_id, "score": "720", "played_at": now.isoformat()},
            headers=CSRF_HEADERS,
        )
    ).status_code == 201

    # Fetch Elo leaderboard (includes today's in-progress scores)
    elo_resp = await client.get("/api/games/krillion/elo")
    assert elo_resp.status_code == 200
    data = elo_resp.json()
    assert data["initial_rating"] == 1200
    assert data["k_factor"] == 32
    assert data["total_rated_individual_days"] == 2
    assert data["total_rated_team_days"] == 2

    # Alice > Bob in individual Elo
    assert data["individuals"][0]["username"] == "alice"
    assert int(data["individuals"][0]["rating"]) > 1200
    assert data["individuals"][0]["daily_wins"] == 2
    assert len(data["individuals"][0]["history"]) == 2
    assert data["individuals"][1]["username"] == "bob"
    assert int(data["individuals"][1]["rating"]) < 1200

    # Alpha > Beta in team Elo
    assert data["teams"][0]["team_name"] == "Alpha"
    assert int(data["teams"][0]["rating"]) > 1200
    assert data["teams"][1]["team_name"] == "Beta"
    assert int(data["teams"][1]["rating"]) < 1200


@pytest.mark.asyncio
async def test_elo_endpoint_returns_400_when_disabled(client: AsyncClient) -> None:
    await _switch(client, "admin")
    resp = await client.post(
        "/api/admin/games",
        json={
            "slug": "no-elo-game",
            "name": "No Elo Game",
            "score_direction": "DESC",
            "individual_strategy": "average",
            "teams_enabled": True,
            "team_strategy": "unweighted_average",
            "config": {"elo_enabled": False},
        },
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 201

    elo_resp = await client.get("/api/games/no-elo-game/elo")
    assert elo_resp.status_code == 400
