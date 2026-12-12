from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from app.scoring.domain import (
    PlayerInfo,
    ScoringRules,
    SubmissionRecord,
    TeamInfo,
    TeamMemberInfo,
)
from app.scoring.elo import compute_elo_leaderboard
from app.scoring.templates import get_template


def _dt(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 3, day, hour, 0, tzinfo=UTC)


def test_daily_challenge_elo_template_defaults() -> None:
    tpl = get_template("daily_challenge_elo")
    assert tpl is not None
    assert tpl.score_direction == "DESC"
    assert tpl.teams_enabled is True
    assert tpl.team_strategy == "unweighted_average"
    assert tpl.config["elo_enabled"] is True
    assert tpl.config["elo_initial_rating"] == 1200
    assert tpl.config["elo_k_factor"] == 32
    assert tpl.config["max_submissions_per_day"] == 1


def test_elo_solo_day_produces_no_rating_change() -> None:
    u1 = uuid4()
    players = [PlayerInfo(user_id=u1, username="alice", display_name="Alice")]
    rules = ScoringRules(score_direction="DESC", teams_enabled=False, elo_enabled=True)
    subs = [
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u1,
            team_id=None,
            score=Decimal("500"),
            played_at=_dt(1),
        )
    ]

    result = compute_elo_leaderboard(
        rules=rules,
        players=players,
        teams=[],
        members=[],
        submissions=subs,
    )
    assert result.total_rated_individual_days == 0
    assert result.individuals == ()


def test_elo_zero_sum_and_direction_desc_and_asc() -> None:
    u1, u2, u3 = uuid4(), uuid4(), uuid4()
    players = [
        PlayerInfo(user_id=u1, username="alice", display_name="Alice"),
        PlayerInfo(user_id=u2, username="bob", display_name="Bob"),
        PlayerInfo(user_id=u3, username="carol", display_name="Carol"),
    ]
    subs = [
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u1,
            team_id=None,
            score=Decimal("900"),
            played_at=_dt(1),
        ),
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u2,
            team_id=None,
            score=Decimal("700"),
            played_at=_dt(1),
        ),
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u3,
            team_id=None,
            score=Decimal("500"),
            played_at=_dt(1),
        ),
        # Day 2: upset — Carol beats everyone
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u1,
            team_id=None,
            score=Decimal("400"),
            played_at=_dt(2),
        ),
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u2,
            team_id=None,
            score=Decimal("600"),
            played_at=_dt(2),
        ),
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u3,
            team_id=None,
            score=Decimal("950"),
            played_at=_dt(2),
        ),
    ]

    desc_rules = ScoringRules(
        score_direction="DESC",
        teams_enabled=False,
        elo_enabled=True,
        elo_initial_rating=1200,
        elo_k_factor=32,
    )
    res_desc = compute_elo_leaderboard(
        rules=desc_rules,
        players=players,
        teams=[],
        members=[],
        submissions=subs,
    )
    assert res_desc.total_rated_individual_days == 2
    assert len(res_desc.individuals) == 3

    # Strictly zero-sum: sum of all raw ratings equals 3 * 1200
    total_raw = sum((e.raw_rating for e in res_desc.individuals), Decimal("0"))
    assert abs(total_raw - Decimal("3600")) < Decimal("1e-20")

    # Day 2 upset by Carol (lower rated) gives a bigger positive delta than Alice's Day 1 win
    carol_entry = next(e for e in res_desc.individuals if e.user_id == u3)
    alice_entry = next(e for e in res_desc.individuals if e.user_id == u1)
    assert carol_entry.history[0].raw_delta > alice_entry.history[1].raw_delta
    assert carol_entry.rating > alice_entry.rating

    # ASC direction reverses outcomes on Day 1
    asc_rules = ScoringRules(
        score_direction="ASC",
        teams_enabled=False,
        elo_enabled=True,
        elo_initial_rating=1200,
        elo_k_factor=32,
    )
    res_asc = compute_elo_leaderboard(
        rules=asc_rules,
        players=players,
        teams=[],
        members=[],
        submissions=subs[:3],
    )
    assert res_asc.individuals[0].user_id == u3
    assert res_asc.individuals[-1].user_id == u1


def test_elo_ties_produce_zero_delta_for_equal_ratings() -> None:
    u1, u2 = uuid4(), uuid4()
    players = [
        PlayerInfo(user_id=u1, username="alice", display_name="Alice"),
        PlayerInfo(user_id=u2, username="bob", display_name="Bob"),
    ]
    subs = [
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u1,
            team_id=None,
            score=Decimal("800"),
            played_at=_dt(1),
        ),
        SubmissionRecord(
            submission_id=uuid4(),
            user_id=u2,
            team_id=None,
            score=Decimal("800"),
            played_at=_dt(1),
        ),
    ]
    rules = ScoringRules(score_direction="DESC", teams_enabled=False, elo_enabled=True)
    res = compute_elo_leaderboard(
        rules=rules,
        players=players,
        teams=[],
        members=[],
        submissions=subs,
    )
    assert len(res.individuals) == 2
    assert all(e.rating == Decimal("1200") for e in res.individuals)
    assert all(e.delta == Decimal("0") for e in res.individuals)
    assert all(e.rank == 1 for e in res.individuals)


def test_elo_tracks_both_individuals_and_teams() -> None:
    t1, t2, t3 = uuid4(), uuid4(), uuid4()
    u1, u2, u3, u4 = uuid4(), uuid4(), uuid4(), uuid4()

    teams = [
        TeamInfo(team_id=t1, name="Alpha"),
        TeamInfo(team_id=t2, name="Beta"),
        TeamInfo(team_id=t3, name="Gamma"),
    ]
    members = [
        TeamMemberInfo(team_id=t1, user_id=u1, username="a1", display_name="A1"),
        TeamMemberInfo(team_id=t1, user_id=u2, username="a2", display_name="A2"),
        TeamMemberInfo(team_id=t2, user_id=u3, username="b1", display_name="B1"),
        TeamMemberInfo(team_id=t2, user_id=u4, username="b2", display_name="B2"),
    ]
    players = [
        PlayerInfo(user_id=u1, username="a1", display_name="A1", team_id=t1, team_name="Alpha"),
        PlayerInfo(user_id=u2, username="a2", display_name="A2", team_id=t1, team_name="Alpha"),
        PlayerInfo(user_id=u3, username="b1", display_name="B1", team_id=t2, team_name="Beta"),
        PlayerInfo(user_id=u4, username="b2", display_name="B2", team_id=t2, team_name="Beta"),
    ]
    # Day 1: Alpha avg = 900, Beta avg = 700 -> Alpha wins
    # Day 2: Alpha avg = 850, Beta avg = 800 -> Alpha wins again
    subs = [
        SubmissionRecord(uuid4(), u1, t1, Decimal("1000"), _dt(1)),
        SubmissionRecord(uuid4(), u2, t1, Decimal("800"), _dt(1)),
        SubmissionRecord(uuid4(), u3, t2, Decimal("750"), _dt(1)),
        SubmissionRecord(uuid4(), u4, t2, Decimal("650"), _dt(1)),
        SubmissionRecord(uuid4(), u1, t1, Decimal("900"), _dt(2)),
        SubmissionRecord(uuid4(), u2, t1, Decimal("800"), _dt(2)),
        SubmissionRecord(uuid4(), u3, t2, Decimal("850"), _dt(2)),
        SubmissionRecord(uuid4(), u4, t2, Decimal("750"), _dt(2)),
    ]

    rules = ScoringRules(
        score_direction="DESC",
        individual_strategy="best",
        teams_enabled=True,
        team_strategy="unweighted_average",
        decimals=0,
        elo_enabled=True,
        elo_initial_rating=1200,
        elo_k_factor=32,
    )
    res = compute_elo_leaderboard(
        rules=rules,
        players=players,
        teams=teams,
        members=members,
        submissions=subs,
    )

    assert res.total_rated_individual_days == 2
    assert res.total_rated_team_days == 2
    assert len(res.teams) == 2
    assert len(res.unranked_teams) == 1
    assert res.unranked_teams[0].team_name == "Gamma"
    assert res.unranked_teams[0].rank is None

    # Alpha beat Beta both days
    assert res.teams[0].team_name == "Alpha"
    assert res.teams[0].rank == 1
    assert res.teams[0].daily_wins == 2
    assert res.teams[0].rating > Decimal("1200")
    assert res.teams[1].team_name == "Beta"
    assert res.teams[1].rank == 2
    assert res.teams[1].rating < Decimal("1200")

    # Team Elo is also strictly zero-sum
    team_sum = sum((t.raw_rating for t in res.teams), Decimal("0"))
    assert abs(team_sum - Decimal("2400")) < Decimal("1e-20")
