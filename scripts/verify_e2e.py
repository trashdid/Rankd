#!/usr/bin/env python3
"""Gate 4: Automated End-to-End Smoke Test against a live Rankd container."""

from __future__ import annotations

import os
import sys
import time
from decimal import Decimal
from typing import Any

import httpx

BASE_URL = os.environ.get("RANKD_E2E_URL", "http://127.0.0.1:8088").rstrip("/")
CSRF = {"X-Requested-With": "Rankd"}


def wait_for_health(client: httpx.Client, timeout_s: int = 45) -> dict[str, Any]:
    deadline = time.time() + timeout_s
    last_err: str = ""
    while time.time() < deadline:
        try:
            r = client.get("/api/health", timeout=3.0)
            if r.status_code == 200:
                return dict(r.json())
            last_err = f"status={r.status_code} body={r.text}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(1.0)
    raise RuntimeError(f"Rankd did not become healthy within {timeout_s}s: {last_err}")


def switch_persona(client: httpx.Client, username: str) -> dict[str, Any]:
    personas = client.get("/api/auth/dev-users").json()
    target = next(p for p in personas if p["username"] == username)
    r = client.post("/api/auth/dev-switch", json={"user_id": target["id"]}, headers=CSRF)
    r.raise_for_status()
    return dict(r.json())


def main() -> None:
    print(f"==> Running Rankd E2E smoke test against {BASE_URL}")
    with httpx.Client(base_url=BASE_URL, follow_redirects=True, timeout=10.0) as client:
        # 1. Health check & clean 0-game state
        health = wait_for_health(client)
        assert health["status"] == "ok" and health["database"] == "ok", health
        print(f"  [OK] Health check passed (migration_head={health['migration_head']})")

        # 2. Compiled React SPA loads cleanly
        spa = client.get("/")
        assert spa.status_code == 200 and "<div id=\"root\">" in spa.text
        print("  [OK] Compiled React SPA served at /")

        # 3. Unauthenticated read lockdown, then clean 0-game initial state + template catalog
        assert client.get("/api/games").status_code == 401
        assert client.get("/api/game-templates").status_code == 401
        print("  [OK] Unauthenticated read endpoints return 401")

        # 4. Switch to admin and verify clean 0-game state + 7 templates, then create two games
        switch_persona(client, "admin")
        games_initial = client.get("/api/games").json()
        assert games_initial == [], f"Expected 0 initial games, got {len(games_initial)}"
        templates = client.get("/api/game-templates").json()
        tpl_keys = {t["key"] for t in templates}
        assert {
            "squad_average",
            "squad_weighted",
            "high_score",
            "time_trial",
            "season_points",
            "tournament",
            "custom",
        } == tpl_keys
        print("  [OK] Clean 0-game initial state & 7 game templates verified")
        users = client.get("/api/admin/users").json()
        by_user = {u["username"]: u["id"] for u in users}

        g_squad = client.post(
            "/api/admin/games",
            json={
                "slug": "e2e-squad",
                "name": "E2E Squad Cup",
                "template_key": "squad_weighted",
                "score_direction": "DESC",
                "individual_strategy": "average",
                "teams_enabled": True,
                "team_strategy": "weighted_average",
                "config": {"score_unit": "pts", "decimals": 2, "edit_window_hours": 24, "auto_approve": True},
            },
            headers=CSRF,
        )
        g_squad.raise_for_status()
        squad_id = g_squad.json()["id"]

        g_time = client.post(
            "/api/admin/games",
            json={
                "slug": "e2e-timetrial",
                "name": "E2E Time Trial",
                "template_key": "custom",
                "score_direction": "ASC",
                "individual_strategy": "best",
                "teams_enabled": False,
                "team_strategy": "unweighted_average",
                "config": {"score_unit": "sec", "decimals": 2, "edit_window_hours": 0, "auto_approve": True},
            },
            headers=CSRF,
        )
        g_time.raise_for_status()
        time_id = g_time.json()["id"]
        print("  [OK] Created preset template game & custom ASC game")

        # 5. Create team with unequal weights (1.0, 2.5, and inactive 1.5)
        t_alpha = client.post(
            f"/api/admin/games/{squad_id}/teams",
            json={"name": "Alpha Squad"},
            headers=CSRF,
        )
        t_alpha.raise_for_status()
        alpha_id = t_alpha.json()["id"]

        for uname, w in [("alice", "1.0"), ("bob", "2.5"), ("carol", "1.5")]:
            r = client.put(
                f"/api/admin/teams/{alpha_id}/members",
                json={"user_id": by_user[uname], "weight": w},
                headers=CSRF,
            )
            r.raise_for_status()
        print("  [OK] Configured team roster with weights 1.0, 2.5, and inactive 1.5")

        # 6. Submit scores as Alice & Bob
        switch_persona(client, "alice")
        s1 = client.post("/api/submissions", json={"game_id": squad_id, "score": "100"}, headers=CSRF)
        s1.raise_for_status()
        s2 = client.post("/api/submissions", json={"game_id": squad_id, "score": "80"}, headers=CSRF)
        s2.raise_for_status()
        # Verify self-edit works on 24h game
        edit_ok = client.patch(
            f"/api/submissions/{s2.json()['id']}",
            json={"score": "80.00", "notes": "Updated note"},
            headers=CSRF,
        )
        edit_ok.raise_for_status()

        # Submit on locked (0h edit window) ASC time trial and verify self-edit is rejected (403)
        st1 = client.post("/api/submissions", json={"game_id": time_id, "score": "42.50"}, headers=CSRF)
        st1.raise_for_status()
        st2 = client.post("/api/submissions", json={"game_id": time_id, "score": "39.85"}, headers=CSRF)
        st2.raise_for_status()
        locked_edit = client.patch(
            f"/api/submissions/{st1.json()['id']}",
            json={"score": "30.00"},
            headers=CSRF,
        )
        assert locked_edit.status_code == 403, f"Expected 403 on 0h edit window, got {locked_edit.status_code}"

        switch_persona(client, "bob")
        client.post("/api/submissions", json={"game_id": squad_id, "score": "120"}, headers=CSRF).raise_for_status()
        client.post("/api/submissions", json={"game_id": time_id, "score": "41.10"}, headers=CSRF).raise_for_status()
        print("  [OK] Submitted scores & verified self-edit window enforcement")

        # 7. Assert exact leaderboard math & breakdown payloads (default timeframe is "day")
        lb_squad = client.get("/api/games/e2e-squad/leaderboard").json()
        assert lb_squad["timeframe"] == "day", lb_squad["timeframe"]
        assert Decimal(lb_squad["teams"][0]["score"]) == Decimal("111.43"), lb_squad["teams"]
        assert lb_squad["teams"][0]["active_member_count"] == 2
        assert lb_squad["teams"][0]["total_member_count"] == 3
        assert [i["username"] for i in lb_squad["individuals"]] == ["bob", "alice"]

        lb_time = client.get("/api/games/e2e-timetrial/leaderboard").json()
        assert lb_time["timeframe"] == "day", lb_time["timeframe"]
        assert lb_time["teams"] == []
        assert [i["username"] for i in lb_time["individuals"]] == ["alice", "bob"]
        assert Decimal(lb_time["individuals"][0]["score"]) == Decimal("39.85")
        print("  [OK] Exact Individual & Team leaderboard calculations verified across both games")

    print("==> Gate 4 E2E Smoke Test PASSED!")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"E2E FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
