from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from uuid import UUID
from zoneinfo import ZoneInfo

from app.scoring.domain import (
    EloDayEvent,
    EloIndividualRanking,
    EloLeaderboardResult,
    EloTeamRanking,
    PlayerInfo,
    ScoringRules,
    SubmissionRecord,
    TeamInfo,
    TeamMemberInfo,
)
from app.scoring.engine import SCORING_DECIMAL_PREC, compute_leaderboard, round_score

ZERO = Decimal("0")
HALF = Decimal("0.5")
ONE = Decimal("1")
TEN = Decimal("10")
ELO_SCALE = Decimal("400")


def _pairwise_outcome(
    score_a: Decimal,
    score_b: Decimal,
    direction: str,
) -> Decimal:
    if score_a == score_b:
        return HALF
    if direction == "ASC":
        return ONE if score_a < score_b else ZERO
    return ONE if score_a > score_b else ZERO


def _compute_daily_deltas(
    participants: Sequence[tuple[UUID, Decimal]],
    ratings: dict[UUID, Decimal],
    k_factor: Decimal,
    direction: str,
) -> dict[UUID, Decimal]:
    """Compute zero-sum pairwise multiplayer Elo deltas for a single day.

    Each participant is compared against all N-1 opponents using start-of-day ratings,
    scaled by K / (N - 1) so the maximum single-day swing is bounded by K regardless of field size.
    """
    n = len(participants)
    if n < 2:
        return {}

    scale = k_factor / Decimal(n - 1)
    deltas: dict[UUID, Decimal] = {}

    for id_i, score_i in participants:
        rating_i = ratings[id_i]
        total_diff = ZERO
        for id_j, score_j in participants:
            if id_i == id_j:
                continue
            rating_j = ratings[id_j]
            exponent = (rating_j - rating_i) / ELO_SCALE
            expected = ONE / (ONE + (TEN**exponent))
            actual = _pairwise_outcome(score_i, score_j, direction)
            total_diff += actual - expected
        deltas[id_i] = scale * total_diff

    return deltas


def compute_elo_leaderboard(
    rules: ScoringRules,
    players: Sequence[PlayerInfo],
    teams: Sequence[TeamInfo],
    members: Sequence[TeamMemberInfo],
    submissions: Sequence[SubmissionRecord],
    tz_name: str = "UTC",
    max_history: int = 30,
) -> EloLeaderboardResult:
    """Deterministically replay daily leaderboards in chronological order to compute Elo."""
    with localcontext() as ctx:
        ctx.prec = SCORING_DECIMAL_PREC
        return _compute_elo_leaderboard_impl(
            rules=rules,
            players=players,
            teams=teams,
            members=members,
            submissions=submissions,
            tz_name=tz_name,
            max_history=max_history,
        )


def _compute_elo_leaderboard_impl(
    rules: ScoringRules,
    players: Sequence[PlayerInfo],
    teams: Sequence[TeamInfo],
    members: Sequence[TeamMemberInfo],
    submissions: Sequence[SubmissionRecord],
    tz_name: str = "UTC",
    max_history: int = 30,
) -> EloLeaderboardResult:
    tz = ZoneInfo(tz_name)
    initial = Decimal(rules.elo_initial_rating)
    k_factor = Decimal(rules.elo_k_factor)

    players_by_id: dict[UUID, PlayerInfo] = {p.user_id: p for p in players}
    teams_by_id: dict[UUID, TeamInfo] = {t.team_id: t for t in teams}

    subs_by_day: dict[date, list[SubmissionRecord]] = defaultdict(list)
    for sub in submissions:
        local_day = sub.played_at.astimezone(tz).date()
        subs_by_day[local_day].append(sub)

    indiv_ratings: dict[UUID, Decimal] = {}
    indiv_peaks: dict[UUID, Decimal] = {}
    indiv_wins: dict[UUID, int] = defaultdict(int)
    indiv_history: dict[UUID, list[EloDayEvent]] = defaultdict(list)
    total_rated_indiv_days = 0

    team_ratings: dict[UUID, Decimal] = {}
    team_peaks: dict[UUID, Decimal] = {}
    team_wins: dict[UUID, int] = defaultdict(int)
    team_history: dict[UUID, list[EloDayEvent]] = defaultdict(list)
    total_rated_team_days = 0

    for day in sorted(subs_by_day.keys()):
        day_subs = subs_by_day[day]
        # Pass all submissions for this single calendar day with timeframe="all"
        # so the exact daily scoring rules (individual & team strategies) are reused.
        day_ref = datetime(day.year, day.month, day.day, 12, 0, tzinfo=tz).astimezone(UTC)
        day_result = compute_leaderboard(
            rules=rules,
            players=players,
            teams=teams,
            members=members,
            submissions=day_subs,
            timeframe="all",
            now=day_ref,
            tz_name=tz_name,
        )

        # Individual Elo update for this day
        if len(day_result.individuals) >= 2:
            total_rated_indiv_days += 1
            for entry in day_result.individuals:
                if entry.user_id not in indiv_ratings:
                    indiv_ratings[entry.user_id] = initial
                    indiv_peaks[entry.user_id] = initial

            participants = [(e.user_id, e.score) for e in day_result.individuals]
            deltas = _compute_daily_deltas(
                participants=participants,
                ratings=indiv_ratings,
                k_factor=k_factor,
                direction=rules.score_direction,
            )
            n_indiv = len(day_result.individuals)
            for entry in day_result.individuals:
                uid = entry.user_id
                raw_before = indiv_ratings[uid]
                raw_delta = deltas[uid]
                raw_after = raw_before + raw_delta
                indiv_ratings[uid] = raw_after
                if raw_after > indiv_peaks[uid]:
                    indiv_peaks[uid] = raw_after
                if entry.rank == 1:
                    indiv_wins[uid] += 1

                rounded_before = round_score(raw_before, 0)
                rounded_after = round_score(raw_after, 0)
                indiv_history[uid].append(
                    EloDayEvent(
                        day=day,
                        daily_score=entry.score,
                        daily_rank=entry.rank,
                        participant_count=n_indiv,
                        rating_before=rounded_before,
                        rating_after=rounded_after,
                        delta=rounded_after - rounded_before,
                        raw_delta=raw_delta,
                    )
                )

        # Team Elo update for this day
        if rules.teams_enabled and len(day_result.teams) >= 2:
            total_rated_team_days += 1
            for t_entry in day_result.teams:
                if t_entry.team_id not in team_ratings:
                    team_ratings[t_entry.team_id] = initial
                    team_peaks[t_entry.team_id] = initial

            team_participants = [
                (t.team_id, t.score) for t in day_result.teams if t.score is not None
            ]
            if len(team_participants) >= 2:
                team_deltas = _compute_daily_deltas(
                    participants=team_participants,
                    ratings=team_ratings,
                    k_factor=k_factor,
                    direction=rules.score_direction,
                )
                n_teams = len(team_participants)
                for t_entry in day_result.teams:
                    if t_entry.score is None or t_entry.rank is None:
                        continue
                    tid = t_entry.team_id
                    raw_before = team_ratings[tid]
                    raw_delta = team_deltas[tid]
                    raw_after = raw_before + raw_delta
                    team_ratings[tid] = raw_after
                    if raw_after > team_peaks[tid]:
                        team_peaks[tid] = raw_after
                    if t_entry.rank == 1:
                        team_wins[tid] += 1

                    rounded_before = round_score(raw_before, 0)
                    rounded_after = round_score(raw_after, 0)
                    team_history[tid].append(
                        EloDayEvent(
                            day=day,
                            daily_score=t_entry.score,
                            daily_rank=t_entry.rank,
                            participant_count=n_teams,
                            rating_before=rounded_before,
                            rating_after=rounded_after,
                            delta=rounded_after - rounded_before,
                            raw_delta=raw_delta,
                        )
                    )

    # Rank individuals
    indiv_candidates: list[
        tuple[PlayerInfo, Decimal, Decimal, Decimal, Decimal, int, int, list[EloDayEvent]]
    ] = []
    for uid, raw_rating in indiv_ratings.items():
        player = players_by_id.get(uid)
        if player is None:
            continue
        hist = indiv_history[uid]
        rounded_rating = round_score(raw_rating, 0)
        rounded_peak = round_score(indiv_peaks[uid], 0)
        last_delta = hist[-1].delta if hist else ZERO
        indiv_candidates.append(
            (
                player,
                rounded_rating,
                raw_rating,
                last_delta,
                rounded_peak,
                len(hist),
                indiv_wins[uid],
                list(reversed(hist))[:max_history],
            )
        )

    indiv_candidates.sort(
        key=lambda item: (
            -item[1],
            -item[6],
            -item[5],
            item[0].display_name.lower(),
            str(item[0].user_id),
        )
    )

    individuals: list[EloIndividualRanking] = []
    prev_rating: Decimal | None = None
    current_rank = 0
    for idx, (
        player,
        rounded_rating,
        raw_rating,
        last_delta,
        rounded_peak,
        rated_days,
        wins,
        recent_hist,
    ) in enumerate(indiv_candidates, start=1):
        if prev_rating is None or rounded_rating != prev_rating:
            current_rank = idx
            prev_rating = rounded_rating
        individuals.append(
            EloIndividualRanking(
                rank=current_rank,
                user_id=player.user_id,
                username=player.username,
                display_name=player.display_name,
                team_id=player.team_id,
                team_name=player.team_name,
                rating=rounded_rating,
                raw_rating=raw_rating,
                delta=last_delta,
                peak_rating=rounded_peak,
                rated_days=rated_days,
                daily_wins=wins,
                history=tuple(recent_hist),
            )
        )

    if not rules.teams_enabled:
        return EloLeaderboardResult(
            initial_rating=rules.elo_initial_rating,
            k_factor=rules.elo_k_factor,
            total_rated_individual_days=total_rated_indiv_days,
            total_rated_team_days=0,
            individuals=tuple(individuals),
            teams=(),
            unranked_teams=(),
        )

    # Rank teams
    team_candidates: list[
        tuple[TeamInfo, Decimal, Decimal, Decimal, Decimal, int, int, list[EloDayEvent]]
    ] = []
    unranked_teams: list[EloTeamRanking] = []
    rounded_initial = round_score(initial, 0)

    for team in teams_by_id.values():
        if team.team_id not in team_ratings:
            unranked_teams.append(
                EloTeamRanking(
                    rank=None,
                    team_id=team.team_id,
                    team_name=team.name,
                    rating=rounded_initial,
                    raw_rating=initial,
                    delta=ZERO,
                    peak_rating=rounded_initial,
                    rated_days=0,
                    daily_wins=0,
                    history=(),
                )
            )
            continue

        raw_rating = team_ratings[team.team_id]
        hist = team_history[team.team_id]
        rounded_rating = round_score(raw_rating, 0)
        rounded_peak = round_score(team_peaks[team.team_id], 0)
        last_delta = hist[-1].delta if hist else ZERO
        team_candidates.append(
            (
                team,
                rounded_rating,
                raw_rating,
                last_delta,
                rounded_peak,
                len(hist),
                team_wins[team.team_id],
                list(reversed(hist))[:max_history],
            )
        )

    team_candidates.sort(
        key=lambda item: (
            -item[1],
            -item[6],
            -item[5],
            item[0].name.lower(),
            str(item[0].team_id),
        )
    )

    ranked_teams: list[EloTeamRanking] = []
    prev_team_rating: Decimal | None = None
    current_team_rank = 0
    for idx, (
        team,
        rounded_rating,
        raw_rating,
        last_delta,
        rounded_peak,
        rated_days,
        wins,
        recent_hist,
    ) in enumerate(team_candidates, start=1):
        if prev_team_rating is None or rounded_rating != prev_team_rating:
            current_team_rank = idx
            prev_team_rating = rounded_rating
        ranked_teams.append(
            EloTeamRanking(
                rank=current_team_rank,
                team_id=team.team_id,
                team_name=team.name,
                rating=rounded_rating,
                raw_rating=raw_rating,
                delta=last_delta,
                peak_rating=rounded_peak,
                rated_days=rated_days,
                daily_wins=wins,
                history=tuple(recent_hist),
            )
        )

    unranked_teams.sort(key=lambda t: (t.team_name.lower(), str(t.team_id)))

    return EloLeaderboardResult(
        initial_rating=rules.elo_initial_rating,
        k_factor=rules.elo_k_factor,
        total_rated_individual_days=total_rated_indiv_days,
        total_rated_team_days=total_rated_team_days,
        individuals=tuple(individuals),
        teams=tuple(ranked_teams),
        unranked_teams=tuple(unranked_teams),
    )
