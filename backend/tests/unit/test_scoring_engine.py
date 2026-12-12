from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.scoring.domain import (
    PlayerInfo,
    ScoringRules,
    SubmissionRecord,
    TeamInfo,
    TeamMemberInfo,
)
from app.scoring.engine import (
    compute_leaderboard,
    compute_timeframe_bounds,
    filter_by_timeframe,
    round_score,
)
from app.scoring.templates import GAME_TEMPLATES, get_template


def _mk_player(
    name: str,
    team_id: UUID | None = None,
    team_name: str | None = None,
) -> PlayerInfo:
    return PlayerInfo(
        user_id=uuid4(),
        username=name.lower().replace(" ", "_"),
        display_name=name,
        team_id=team_id,
        team_name=team_name,
    )


def _mk_sub(
    user_id: UUID,
    score: str | int,
    *,
    team_id: UUID | None = None,
    played_at: datetime | None = None,
    weight: str = "1",
) -> SubmissionRecord:
    return SubmissionRecord(
        submission_id=uuid4(),
        user_id=user_id,
        team_id=team_id,
        score=Decimal(str(score)),
        weight=Decimal(weight),
        played_at=played_at or datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
    )


def test_weighted_average_excludes_inactive_member_and_computes_exact_math() -> None:
    t1 = TeamInfo(team_id=uuid4(), name="Alpha")
    t2 = TeamInfo(team_id=uuid4(), name="Beta")

    alice = _mk_player("Alice", t1.team_id, t1.name)
    bob = _mk_player("Bob", t1.team_id, t1.name)
    carol = _mk_player("Carol", t1.team_id, t1.name)  # inactive
    dave = _mk_player("Dave", t2.team_id, t2.name)

    members = [
        TeamMemberInfo(t1.team_id, alice.user_id, alice.username, alice.display_name, Decimal("1")),
        TeamMemberInfo(t1.team_id, bob.user_id, bob.username, bob.display_name, Decimal("2.5")),
        TeamMemberInfo(t1.team_id, carol.user_id, carol.username, carol.display_name, Decimal("3")),
        TeamMemberInfo(t2.team_id, dave.user_id, dave.username, dave.display_name, Decimal("1")),
    ]

    # Alice avg = (100 + 80) / 2 = 90.00 (w=1.0)
    # Bob avg = 120.00 (w=2.5)
    # Alpha weighted avg = (1*90 + 2.5*120) / (1 + 2.5) = 390 / 3.5 = 111.428571... -> 111.43
    # Dave avg = 100.00
    subs = [
        _mk_sub(alice.user_id, 100, team_id=t1.team_id),
        _mk_sub(alice.user_id, 80, team_id=t1.team_id),
        _mk_sub(bob.user_id, 120, team_id=t1.team_id),
        _mk_sub(dave.user_id, 100, team_id=t2.team_id),
    ]

    rules = ScoringRules(
        score_direction="DESC",
        individual_strategy="average",
        teams_enabled=True,
        team_strategy="weighted_average",
        decimals=2,
        exclude_inactive_members=True,
    )
    result = compute_leaderboard(
        rules=rules,
        players=[alice, bob, carol, dave],
        teams=[t1, t2],
        members=members,
        submissions=subs,
    )

    assert [i.display_name for i in result.individuals] == ["Bob", "Dave", "Alice"]
    assert [i.score for i in result.individuals] == [
        Decimal("120.00"),
        Decimal("100.00"),
        Decimal("90.00"),
    ]
    assert [t.team_name for t in result.teams] == ["Alpha", "Beta"]
    assert result.teams[0].score == Decimal("111.43")
    assert result.teams[0].active_member_count == 2
    assert result.teams[0].total_member_count == 3
    carol_bd = next(m for m in result.teams[0].members if m.user_id == carol.user_id)
    assert carol_bd.is_active is False
    assert carol_bd.effective_weight_share == Decimal("0.0000")
    assert carol_bd.individual_score is None


def test_weighted_average_include_inactive_as_zero_in_desc() -> None:
    t1 = TeamInfo(team_id=uuid4(), name="Alpha")
    alice = _mk_player("Alice", t1.team_id, t1.name)
    carol = _mk_player("Carol", t1.team_id, t1.name)

    members = [
        TeamMemberInfo(t1.team_id, alice.user_id, alice.username, alice.display_name, Decimal("1")),
        TeamMemberInfo(t1.team_id, carol.user_id, carol.username, carol.display_name, Decimal("1")),
    ]
    subs = [_mk_sub(alice.user_id, 100, team_id=t1.team_id)]

    rules = ScoringRules(
        score_direction="DESC",
        individual_strategy="average",
        team_strategy="weighted_average",
        exclude_inactive_members=False,
    )
    result = compute_leaderboard(rules, [alice, carol], [t1], members, subs)
    assert result.teams[0].score == Decimal("50.00")


def test_competition_ties_and_deterministic_ordering() -> None:
    p1 = _mk_player("Charlie")
    p2 = _mk_player("Alice")
    p3 = _mk_player("Bob")
    p4 = _mk_player("Diana")

    # Diana: 100 (rank 1)
    # Alice: 80 with 2 subs (rank 2, sorted before Bob by sub count)
    # Bob: 80 with 1 sub (rank 2)
    # Charlie: 60 (rank 4 — skips 3!)
    subs = [
        _mk_sub(p4.user_id, 100),
        _mk_sub(p2.user_id, 80),
        _mk_sub(p2.user_id, 80),
        _mk_sub(p3.user_id, 80),
        _mk_sub(p1.user_id, 60),
    ]
    rules = ScoringRules(teams_enabled=False)
    res = compute_leaderboard(rules, [p1, p2, p3, p4], [], [], subs)
    assert [(r.rank, r.display_name, r.score) for r in res.individuals] == [
        (1, "Diana", Decimal("100.00")),
        (2, "Alice", Decimal("80.00")),
        (2, "Bob", Decimal("80.00")),
        (4, "Charlie", Decimal("60.00")),
    ]


def test_asc_time_trial_best_and_unweighted_team_average() -> None:
    t1 = TeamInfo(team_id=uuid4(), name="Speedsters")
    t2 = TeamInfo(team_id=uuid4(), name="Cruisers")
    p1 = _mk_player("A", t1.team_id, t1.name)
    p2 = _mk_player("B", t1.team_id, t1.name)
    p3 = _mk_player("C", t2.team_id, t2.name)
    members = [
        TeamMemberInfo(t1.team_id, p1.user_id, p1.username, p1.display_name, Decimal("5")),
        TeamMemberInfo(t1.team_id, p2.user_id, p2.username, p2.display_name, Decimal("1")),
        TeamMemberInfo(t2.team_id, p3.user_id, p3.username, p3.display_name, Decimal("1")),
    ]
    subs = [
        _mk_sub(p1.user_id, "42.50", team_id=t1.team_id),
        _mk_sub(p1.user_id, "40.10", team_id=t1.team_id),
        _mk_sub(p2.user_id, "50.30", team_id=t1.team_id),
        _mk_sub(p3.user_id, "44.00", team_id=t2.team_id),
    ]
    rules = ScoringRules(
        score_direction="ASC",
        individual_strategy="best",
        team_strategy="unweighted_average",
        score_unit="sec",
        decimals=2,
    )
    res = compute_leaderboard(rules, [p1, p2, p3], [t1, t2], members, subs)
    assert [i.display_name for i in res.individuals] == ["A", "C", "B"]
    assert res.individuals[0].score == Decimal("40.10")
    # Cruisers = 44.00, Speedsters = (40.10 + 50.30) / 2 = 45.20 (ignores weights 5 vs 1)
    assert [(t.team_name, t.score) for t in res.teams] == [
        ("Cruisers", Decimal("44.00")),
        ("Speedsters", Decimal("45.20")),
    ]


def test_sum_latest_submission_weighted_and_best_team_strategies() -> None:
    t1 = TeamInfo(team_id=uuid4(), name="Squad")
    p1 = _mk_player("P1", t1.team_id, t1.name)
    p2 = _mk_player("P2", t1.team_id, t1.name)
    members = [
        TeamMemberInfo(t1.team_id, p1.user_id, p1.username, p1.display_name, Decimal("2")),
        TeamMemberInfo(t1.team_id, p2.user_id, p2.username, p2.display_name, Decimal("1")),
    ]
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    subs = [
        _mk_sub(p1.user_id, 10, team_id=t1.team_id, played_at=t0),
        _mk_sub(p1.user_id, 30, team_id=t1.team_id, played_at=t0 + timedelta(hours=1)),
        _mk_sub(p2.user_id, 100, team_id=t1.team_id, played_at=t0 + timedelta(hours=2)),
    ]

    # sum + sum
    r_sum = compute_leaderboard(
        ScoringRules(individual_strategy="sum", team_strategy="sum", decimals=0),
        [p1, p2],
        [t1],
        members,
        subs,
    )
    assert r_sum.individuals[0].score == Decimal("100")
    assert r_sum.teams[0].score == Decimal("140")

    # latest + best
    r_latest = compute_leaderboard(
        ScoringRules(individual_strategy="latest", team_strategy="best", decimals=0),
        [p1, p2],
        [t1],
        members,
        subs,
    )
    p1_row = next(i for i in r_latest.individuals if i.user_id == p1.user_id)
    assert p1_row.score == Decimal("30")
    assert r_latest.teams[0].score == Decimal("100")

    # submission_weighted: (2*10 + 2*30 + 1*100) / (2 + 2 + 1) = 180 / 5 = 36.00
    r_sub_w = compute_leaderboard(
        ScoringRules(
            individual_strategy="average", team_strategy="submission_weighted", decimals=2
        ),
        [p1, p2],
        [t1],
        members,
        subs,
    )
    assert r_sub_w.teams[0].score == Decimal("36.00")


def test_unranked_team_zero_submissions_and_submission_snapshot_mode() -> None:
    t1 = TeamInfo(team_id=uuid4(), name="ActiveTeam")
    t2 = TeamInfo(team_id=uuid4(), name="EmptyTeam")
    p1 = _mk_player("Mover", t2.team_id, t2.name)  # currently on EmptyTeam
    members = [
        TeamMemberInfo(t2.team_id, p1.user_id, p1.username, p1.display_name, Decimal("1")),
    ]
    # Submitted while on ActiveTeam
    subs = [_mk_sub(p1.user_id, 75, team_id=t1.team_id)]

    # current_roster: EmptyTeam gets 75, ActiveTeam is unranked
    res_roster = compute_leaderboard(
        ScoringRules(team_attribution_mode="current_roster"),
        [p1],
        [t1, t2],
        members,
        subs,
    )
    assert [t.team_name for t in res_roster.teams] == ["EmptyTeam"]
    assert [t.team_name for t in res_roster.unranked_teams] == ["ActiveTeam"]
    assert res_roster.unranked_teams[0].rank is None
    assert res_roster.unranked_teams[0].score is None

    # submission_snapshot: ActiveTeam gets 75, EmptyTeam is unranked
    res_snap = compute_leaderboard(
        ScoringRules(team_attribution_mode="submission_snapshot"),
        [p1],
        [t1, t2],
        members,
        subs,
    )
    assert [t.team_name for t in res_snap.teams] == ["ActiveTeam"]
    assert [t.team_name for t in res_snap.unranked_teams] == ["EmptyTeam"]


def test_timeframe_filtering_day_week_month_and_dst() -> None:
    uid = uuid4()
    # Thursday 2026-12-10 15:00 UTC (ISO week 50 of 2026; Monday is Dec 7)
    now = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
    s_today = _mk_sub(uid, 5, played_at=datetime(2026, 12, 10, 0, 0, tzinfo=UTC))
    s_yesterday_same_week = _mk_sub(uid, 10, played_at=datetime(2026, 12, 9, 23, 59, tzinfo=UTC))
    s_last_week_same_month = _mk_sub(uid, 20, played_at=datetime(2026, 12, 6, 23, 59, tzinfo=UTC))
    s_last_month = _mk_sub(uid, 30, played_at=datetime(2026, 11, 30, 23, 59, tzinfo=UTC))
    all_subs = [s_today, s_yesterday_same_week, s_last_week_same_month, s_last_month]

    assert len(filter_by_timeframe(all_subs, "all", now=now)) == 4
    assert len(filter_by_timeframe(all_subs, "month", now=now)) == 3
    assert len(filter_by_timeframe(all_subs, "week", now=now)) == 2
    assert len(filter_by_timeframe(all_subs, "day", now=now)) == 1
    assert filter_by_timeframe(all_subs, "day", now=now)[0].submission_id == s_today.submission_id

    # Non-UTC IANA timezone: 2026-12-10 03:30 UTC is still 2026-12-09 22:30 EST in America/New_York
    ny_now = datetime(2026, 12, 10, 3, 30, tzinfo=UTC)
    ny_start, ny_end = compute_timeframe_bounds("day", tz_name="America/New_York", now=ny_now) or (
        ny_now,
        ny_now,
    )
    assert ny_start == datetime(2026, 12, 9, 5, 0, tzinfo=UTC)
    assert ny_end == datetime(2026, 12, 10, 5, 0, tzinfo=UTC)
    assert (
        len(
            filter_by_timeframe(
                [s_today, s_yesterday_same_week],
                "day",
                now=ny_now,
                tz_name="America/New_York",
            )
        )
        == 2
    )

    # DST spring-forward in America/New_York (2026-03-08 is a 23-hour day: 05:00 UTC -> 04:00 UTC)
    dst_spring = datetime(2026, 3, 8, 12, 0, tzinfo=UTC)
    spring_bounds = compute_timeframe_bounds("day", tz_name="America/New_York", now=dst_spring)
    assert spring_bounds == (
        datetime(2026, 3, 8, 5, 0, tzinfo=UTC),
        datetime(2026, 3, 9, 4, 0, tzinfo=UTC),
    )

    # DST fall-back in America/New_York (2026-11-01 is a 25-hour day: 04:00 UTC -> 05:00 UTC)
    dst_fall = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    fall_bounds = compute_timeframe_bounds("day", tz_name="America/New_York", now=dst_fall)
    assert fall_bounds == (
        datetime(2026, 11, 1, 4, 0, tzinfo=UTC),
        datetime(2026, 11, 2, 5, 0, tzinfo=UTC),
    )


def test_templates_catalog_complete() -> None:
    keys = {t.key for t in GAME_TEMPLATES}
    assert keys == {
        "daily_challenge_elo",
        "squad_average",
        "squad_weighted",
        "high_score",
        "time_trial",
        "season_points",
        "tournament",
        "custom",
    }
    assert GAME_TEMPLATES[0].key == "squad_average"
    assert get_template("squad_average") is not None
    assert get_template("squad_weighted") is not None
    tournament_tpl = get_template("tournament")
    custom_tpl = get_template("custom")
    assert tournament_tpl is not None and tournament_tpl.team_strategy == "unweighted_average"
    assert custom_tpl is not None and custom_tpl.team_strategy == "unweighted_average"
    assert get_template("nonexistent") is None


@settings(max_examples=200)
@given(
    scores=st.lists(
        st.decimals(min_value=Decimal("-10000"), max_value=Decimal("10000"), places=2),
        min_size=1,
        max_size=6,
    ),
    weights=st.lists(
        st.decimals(min_value=Decimal("0.01"), max_value=Decimal("100"), places=2),
        min_size=1,
        max_size=6,
    ),
    scale=st.decimals(min_value=Decimal("0.1"), max_value=Decimal("50"), places=2),
    direction=st.sampled_from(["DESC", "ASC"]),
)
def test_property_weighted_average_bounds_and_scale_invariance(
    scores: list[Decimal],
    weights: list[Decimal],
    scale: Decimal,
    direction: str,
) -> None:
    n = min(len(scores), len(weights))
    scores = scores[:n]
    weights = weights[:n]

    team = TeamInfo(team_id=uuid4(), name="PropTeam")
    players = [_mk_player(f"P{i}", team.team_id, team.name) for i in range(n)]
    members = [
        TeamMemberInfo(team.team_id, p.user_id, p.username, p.display_name, weights[i])
        for i, p in enumerate(players)
    ]
    scaled_members = [
        TeamMemberInfo(team.team_id, p.user_id, p.username, p.display_name, weights[i] * scale)
        for i, p in enumerate(players)
    ]
    subs = [_mk_sub(players[i].user_id, str(scores[i]), team_id=team.team_id) for i in range(n)]

    rules = ScoringRules(
        score_direction="ASC" if direction == "ASC" else "DESC",
        individual_strategy="average",
        team_strategy="weighted_average",
        decimals=2,
        exclude_inactive_members=True,
    )
    res1 = compute_leaderboard(rules, players, [team], members, subs)
    res2 = compute_leaderboard(rules, players, [team], scaled_members, subs)

    assert len(res1.teams) == 1
    assert res1.teams[0].raw_score is not None
    assert res2.teams[0].raw_score is not None

    min_s = min(scores)
    max_s = max(scores)
    # Boundedness: min(S_u) <= S_T <= max(S_u)
    assert min_s - Decimal("0.0001") <= res1.teams[0].raw_score <= max_s + Decimal("0.0001")
    # Weight scale invariance
    assert round_score(res1.teams[0].raw_score, 4) == round_score(res2.teams[0].raw_score, 4)
    assert res1.teams[0].score == res2.teams[0].score


@pytest.mark.parametrize(
    "team_strategy",
    ["weighted_average", "unweighted_average", "submission_weighted", "sum", "best"],
)
def test_zero_division_safety_empty_and_inactive_teams(team_strategy: str) -> None:
    team = TeamInfo(team_id=uuid4(), name="GhostTeam")
    p = _mk_player("Ghost", team.team_id, team.name)
    members = [TeamMemberInfo(team.team_id, p.user_id, p.username, p.display_name, Decimal("1"))]
    rules = ScoringRules(team_strategy=team_strategy, exclude_inactive_members=False)
    res = compute_leaderboard(rules, [p], [team], members, [])
    assert res.teams == ()
    assert len(res.unranked_teams) == 1
    assert res.unranked_teams[0].score is None
