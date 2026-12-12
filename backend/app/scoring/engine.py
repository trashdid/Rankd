from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from uuid import UUID
from zoneinfo import ZoneInfo

from app.scoring.domain import (
    IndividualRanking,
    LeaderboardResult,
    PlayerInfo,
    ScoringRules,
    SubmissionRecord,
    TeamInfo,
    TeamMemberBreakdown,
    TeamMemberInfo,
    TeamRanking,
    Timeframe,
)
from app.scoring.strategies import INDIVIDUAL_STRATEGIES, TEAM_STRATEGIES

SCORING_DECIMAL_PREC = 50


def round_score(value: Decimal, decimals: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = SCORING_DECIMAL_PREC
        quant = Decimal("1") if decimals == 0 else Decimal(f"1e-{decimals}")
        return value.quantize(quant, rounding=ROUND_HALF_UP)


def compute_timeframe_bounds(
    timeframe: Timeframe,
    tz_name: str = "UTC",
    now: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    """Return [start_utc, end_utc) bounds for 'week' or 'month' in tz_name, or None for 'all'."""
    if timeframe == "all":
        return None

    tz = ZoneInfo(tz_name)
    ref = (now or datetime.now(UTC)).astimezone(tz)

    if timeframe == "month":
        start_local = datetime(ref.year, ref.month, 1, tzinfo=tz)
        if ref.month == 12:
            end_local = datetime(ref.year + 1, 1, 1, tzinfo=tz)
        else:
            end_local = datetime(ref.year, ref.month + 1, 1, tzinfo=tz)
        return start_local.astimezone(UTC), end_local.astimezone(UTC)

    if timeframe == "week":
        monday_date = ref.date() - timedelta(days=ref.weekday())
        start_local = datetime(monday_date.year, monday_date.month, monday_date.day, tzinfo=tz)
        next_monday = monday_date + timedelta(days=7)
        end_local = datetime(next_monday.year, next_monday.month, next_monday.day, tzinfo=tz)
        return start_local.astimezone(UTC), end_local.astimezone(UTC)

    raise ValueError(f"Unsupported timeframe: {timeframe!r}")


def filter_by_timeframe(
    submissions: Sequence[SubmissionRecord],
    timeframe: Timeframe,
    now: datetime | None = None,
    tz_name: str = "UTC",
) -> list[SubmissionRecord]:
    if timeframe == "all":
        return list(submissions)

    tz = ZoneInfo(tz_name)
    ref = (now or datetime.now(UTC)).astimezone(tz)

    if timeframe == "month":
        return [
            s
            for s in submissions
            if s.played_at.astimezone(tz).year == ref.year
            and s.played_at.astimezone(tz).month == ref.month
        ]

    if timeframe == "week":
        ref_iso = ref.isocalendar()
        return [
            s
            for s in submissions
            if s.played_at.astimezone(tz).isocalendar()[:2] == (ref_iso.year, ref_iso.week)
        ]

    raise ValueError(f"Unsupported timeframe: {timeframe!r}")


def _score_sort_key(score: Decimal, direction: str) -> Decimal:
    return score if direction == "ASC" else -score


def compute_leaderboard(
    rules: ScoringRules,
    players: Sequence[PlayerInfo],
    teams: Sequence[TeamInfo],
    members: Sequence[TeamMemberInfo],
    submissions: Sequence[SubmissionRecord],
    timeframe: Timeframe = "all",
    now: datetime | None = None,
    tz_name: str = "UTC",
) -> LeaderboardResult:
    with localcontext() as ctx:
        ctx.prec = SCORING_DECIMAL_PREC
        return _compute_leaderboard_impl(
            rules=rules,
            players=players,
            teams=teams,
            members=members,
            submissions=submissions,
            timeframe=timeframe,
            now=now,
            tz_name=tz_name,
        )


def _compute_leaderboard_impl(
    rules: ScoringRules,
    players: Sequence[PlayerInfo],
    teams: Sequence[TeamInfo],
    members: Sequence[TeamMemberInfo],
    submissions: Sequence[SubmissionRecord],
    timeframe: Timeframe = "all",
    now: datetime | None = None,
    tz_name: str = "UTC",
) -> LeaderboardResult:
    indiv_strategy = INDIVIDUAL_STRATEGIES.get(rules.individual_strategy)
    if indiv_strategy is None:
        raise ValueError(f"Unknown individual strategy: {rules.individual_strategy!r}")

    team_strategy = TEAM_STRATEGIES.get(rules.team_strategy)
    if rules.teams_enabled and team_strategy is None:
        raise ValueError(f"Unknown team strategy: {rules.team_strategy!r}")

    filtered = filter_by_timeframe(submissions, timeframe=timeframe, now=now, tz_name=tz_name)

    players_by_id: dict[UUID, PlayerInfo] = {p.user_id: p for p in players}
    subs_by_user: dict[UUID, list[SubmissionRecord]] = defaultdict(list)
    for sub in filtered:
        subs_by_user[sub.user_id].append(sub)

    # Sort each player's submissions newest-first for consistent breakdown display
    for user_subs in subs_by_user.values():
        user_subs.sort(key=lambda s: (s.played_at, str(s.submission_id)), reverse=True)

    raw_individual_scores: dict[UUID, Decimal] = {}
    indiv_candidates: list[tuple[PlayerInfo, Decimal, Decimal, list[SubmissionRecord]]] = []

    for user_id, user_subs in subs_by_user.items():
        if len(user_subs) < rules.min_submissions_per_player:
            continue
        player = players_by_id.get(user_id)
        if player is None:
            continue
        raw_val = indiv_strategy(user_subs, rules)
        rounded_val = round_score(raw_val, rules.decimals)
        raw_individual_scores[user_id] = raw_val
        indiv_candidates.append((player, rounded_val, raw_val, user_subs))

    indiv_candidates.sort(
        key=lambda item: (
            _score_sort_key(item[1], rules.score_direction),
            -len(item[3]),
            item[0].display_name.lower(),
            str(item[0].user_id),
        )
    )

    individuals: list[IndividualRanking] = []
    prev_score: Decimal | None = None
    current_rank = 0
    for idx, (player, rounded_val, raw_val, user_subs) in enumerate(indiv_candidates, start=1):
        if prev_score is None or rounded_val != prev_score:
            current_rank = idx
            prev_score = rounded_val
        individuals.append(
            IndividualRanking(
                rank=current_rank,
                user_id=player.user_id,
                username=player.username,
                display_name=player.display_name,
                team_id=player.team_id,
                team_name=player.team_name,
                score=rounded_val,
                raw_score=raw_val,
                submission_count=len(user_subs),
                submissions=tuple(user_subs),
            )
        )

    if not rules.teams_enabled:
        return LeaderboardResult(
            timeframe=timeframe,
            individuals=tuple(individuals),
            teams=(),
            unranked_teams=(),
        )

    assert team_strategy is not None
    members_by_team: dict[UUID, list[TeamMemberInfo]] = defaultdict(list)
    for member in members:
        members_by_team[member.team_id].append(member)

    ranked_team_candidates: list[
        tuple[TeamInfo, Decimal, Decimal, int, int, int, list[TeamMemberBreakdown]]
    ] = []
    unranked_teams: list[TeamRanking] = []

    for team in teams:
        roster = sorted(
            members_by_team.get(team.team_id, []),
            key=lambda m: (m.display_name.lower(), str(m.user_id)),
        )

        if rules.team_attribution_mode == "submission_snapshot":
            team_subs_by_user: dict[UUID, list[SubmissionRecord]] = defaultdict(list)
            for sub in filtered:
                if sub.team_id == team.team_id:
                    team_subs_by_user[sub.user_id].append(sub)
            for user_subs in team_subs_by_user.values():
                user_subs.sort(key=lambda s: (s.played_at, str(s.submission_id)), reverse=True)

            team_indiv_scores: dict[UUID, Decimal] = {}
            for uid, u_subs in team_subs_by_user.items():
                if len(u_subs) >= rules.min_submissions_per_player:
                    team_indiv_scores[uid] = indiv_strategy(u_subs, rules)

            # Include roster members plus any former members who submitted under this team snapshot
            roster_ids = {m.user_id for m in roster}
            effective_roster = list(roster)
            for uid in team_subs_by_user:
                if uid not in roster_ids:
                    p = players_by_id.get(uid)
                    if p is not None:
                        effective_roster.append(
                            TeamMemberInfo(
                                team_id=team.team_id,
                                user_id=p.user_id,
                                username=p.username,
                                display_name=p.display_name,
                                weight=Decimal("1"),
                            )
                        )
        else:
            effective_roster = roster
            team_subs_by_user = {m.user_id: subs_by_user.get(m.user_id, []) for m in roster}
            team_indiv_scores = {
                m.user_id: raw_individual_scores[m.user_id]
                for m in roster
                if m.user_id in raw_individual_scores
            }

        raw_team_score, breakdowns = team_strategy(
            effective_roster, team_indiv_scores, team_subs_by_user, rules
        )
        rounded_breakdowns = [
            TeamMemberBreakdown(
                user_id=b.user_id,
                username=b.username,
                display_name=b.display_name,
                weight=b.weight,
                effective_weight_share=round_score(b.effective_weight_share, 4),
                individual_score=(
                    round_score(b.individual_score, rules.decimals)
                    if b.individual_score is not None
                    else None
                ),
                weighted_contribution=(
                    round_score(b.weighted_contribution, rules.decimals)
                    if b.weighted_contribution is not None
                    else None
                ),
                submission_count=b.submission_count,
                is_active=b.is_active,
            )
            for b in breakdowns
        ]
        active_count = sum(1 for b in rounded_breakdowns if b.is_active)
        total_subs = sum(b.submission_count for b in rounded_breakdowns)

        if raw_team_score is None:
            unranked_teams.append(
                TeamRanking(
                    rank=None,
                    team_id=team.team_id,
                    team_name=team.name,
                    score=None,
                    raw_score=None,
                    active_member_count=active_count,
                    total_member_count=len(effective_roster),
                    submission_count=total_subs,
                    members=tuple(rounded_breakdowns),
                )
            )
        else:
            rounded_team_score = round_score(raw_team_score, rules.decimals)
            ranked_team_candidates.append(
                (
                    team,
                    rounded_team_score,
                    raw_team_score,
                    active_count,
                    len(effective_roster),
                    total_subs,
                    rounded_breakdowns,
                )
            )

    ranked_team_candidates.sort(
        key=lambda item: (
            _score_sort_key(item[1], rules.score_direction),
            -item[5],
            item[0].name.lower(),
            str(item[0].team_id),
        )
    )

    ranked_teams: list[TeamRanking] = []
    prev_team_score: Decimal | None = None
    current_team_rank = 0
    for idx, (
        team,
        rounded_val,
        raw_val,
        active_count,
        total_members,
        total_subs,
        breakdowns,
    ) in enumerate(ranked_team_candidates, start=1):
        if prev_team_score is None or rounded_val != prev_team_score:
            current_team_rank = idx
            prev_team_score = rounded_val
        ranked_teams.append(
            TeamRanking(
                rank=current_team_rank,
                team_id=team.team_id,
                team_name=team.name,
                score=rounded_val,
                raw_score=raw_val,
                active_member_count=active_count,
                total_member_count=total_members,
                submission_count=total_subs,
                members=tuple(breakdowns),
            )
        )

    unranked_teams.sort(key=lambda t: (t.team_name.lower(), str(t.team_id)))

    return LeaderboardResult(
        timeframe=timeframe,
        individuals=tuple(individuals),
        teams=tuple(ranked_teams),
        unranked_teams=tuple(unranked_teams),
    )
