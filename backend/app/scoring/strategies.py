from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.scoring.domain import (
    ScoringRules,
    SubmissionRecord,
    TeamMemberBreakdown,
    TeamMemberInfo,
)

ZERO = Decimal("0")
ONE = Decimal("1")


class IndividualStrategy(Protocol):
    def __call__(
        self,
        submissions: Sequence[SubmissionRecord],
        rules: ScoringRules,
    ) -> Decimal: ...


class TeamStrategy(Protocol):
    def __call__(
        self,
        members: Sequence[TeamMemberInfo],
        individual_scores: dict[UUID, Decimal],
        member_submissions: dict[UUID, list[SubmissionRecord]],
        rules: ScoringRules,
    ) -> tuple[Decimal | None, list[TeamMemberBreakdown]]: ...


INDIVIDUAL_STRATEGIES: dict[str, IndividualStrategy] = {}
TEAM_STRATEGIES: dict[str, TeamStrategy] = {}


def register_individual_strategy(
    name: str,
) -> Callable[[IndividualStrategy], IndividualStrategy]:
    def decorator(fn: IndividualStrategy) -> IndividualStrategy:
        INDIVIDUAL_STRATEGIES[name] = fn
        return fn

    return decorator


def register_team_strategy(name: str) -> Callable[[TeamStrategy], TeamStrategy]:
    def decorator(fn: TeamStrategy) -> TeamStrategy:
        TEAM_STRATEGIES[name] = fn
        return fn

    return decorator


@register_individual_strategy("average")
def individual_average(submissions: Sequence[SubmissionRecord], rules: ScoringRules) -> Decimal:
    del rules
    total = sum((s.score for s in submissions), ZERO)
    return total / Decimal(len(submissions))


@register_individual_strategy("best")
def individual_best(submissions: Sequence[SubmissionRecord], rules: ScoringRules) -> Decimal:
    scores = [s.score for s in submissions]
    return min(scores) if rules.score_direction == "ASC" else max(scores)


@register_individual_strategy("sum")
def individual_sum(submissions: Sequence[SubmissionRecord], rules: ScoringRules) -> Decimal:
    del rules
    return sum((s.score for s in submissions), ZERO)


@register_individual_strategy("latest")
def individual_latest(submissions: Sequence[SubmissionRecord], rules: ScoringRules) -> Decimal:
    del rules
    latest = max(submissions, key=lambda s: (s.played_at, str(s.submission_id)))
    return latest.score


def _included_members_for_average(
    members: Sequence[TeamMemberInfo],
    individual_scores: dict[UUID, Decimal],
    rules: ScoringRules,
) -> tuple[list[tuple[TeamMemberInfo, Decimal, bool]], int]:
    """Return list of (member, effective_score_or_0, is_active) for included members & active count.

    When `exclude_inactive_members=False` and `score_direction == 'DESC'`, inactive roster members
    contribute 0 to the average. For `ASC` (lower is better), inactive members are always excluded
    so missing players do not grant a 0.00 best time.
    """
    active_count = sum(1 for m in members if m.user_id in individual_scores)
    include_zero_for_inactive = (not rules.exclude_inactive_members) and (
        rules.score_direction == "DESC"
    )
    included: list[tuple[TeamMemberInfo, Decimal, bool]] = []
    for member in members:
        if member.user_id in individual_scores:
            included.append((member, individual_scores[member.user_id], True))
        elif include_zero_for_inactive:
            included.append((member, ZERO, False))
    return included, active_count


@register_team_strategy("weighted_average")
def team_weighted_average(
    members: Sequence[TeamMemberInfo],
    individual_scores: dict[UUID, Decimal],
    member_submissions: dict[UUID, list[SubmissionRecord]],
    rules: ScoringRules,
) -> tuple[Decimal | None, list[TeamMemberBreakdown]]:
    included, active_count = _included_members_for_average(members, individual_scores, rules)
    included_ids = {m.user_id for m, _, _ in included}
    weight_sum = sum((m.weight for m, _, _ in included), ZERO)

    if active_count < rules.min_active_members_per_team or weight_sum <= ZERO:
        return None, _inactive_breakdowns(members, individual_scores, member_submissions)

    weighted_total = sum((m.weight * score for m, score, _ in included), ZERO)
    team_score = weighted_total / weight_sum

    breakdowns: list[TeamMemberBreakdown] = []
    for member in members:
        subs = member_submissions.get(member.user_id, [])
        is_active = member.user_id in individual_scores
        if member.user_id in included_ids:
            eff_score = individual_scores.get(member.user_id, ZERO)
            share = member.weight / weight_sum
            contribution = share * eff_score
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=share,
                    individual_score=individual_scores.get(member.user_id),
                    weighted_contribution=contribution,
                    submission_count=len(subs),
                    is_active=is_active,
                )
            )
        else:
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=ZERO,
                    individual_score=None,
                    weighted_contribution=None,
                    submission_count=len(subs),
                    is_active=False,
                )
            )

    return team_score, breakdowns


@register_team_strategy("unweighted_average")
def team_unweighted_average(
    members: Sequence[TeamMemberInfo],
    individual_scores: dict[UUID, Decimal],
    member_submissions: dict[UUID, list[SubmissionRecord]],
    rules: ScoringRules,
) -> tuple[Decimal | None, list[TeamMemberBreakdown]]:
    equal_members = [
        TeamMemberInfo(
            team_id=m.team_id,
            user_id=m.user_id,
            username=m.username,
            display_name=m.display_name,
            weight=ONE,
        )
        for m in members
    ]
    return team_weighted_average(equal_members, individual_scores, member_submissions, rules)


@register_team_strategy("submission_weighted")
def team_submission_weighted(
    members: Sequence[TeamMemberInfo],
    individual_scores: dict[UUID, Decimal],
    member_submissions: dict[UUID, list[SubmissionRecord]],
    rules: ScoringRules,
) -> tuple[Decimal | None, list[TeamMemberBreakdown]]:
    active_members = [m for m in members if m.user_id in individual_scores]
    if len(active_members) < rules.min_active_members_per_team:
        return None, _inactive_breakdowns(members, individual_scores, member_submissions)

    total_weight = ZERO
    total_weighted_score = ZERO
    member_effective_weights: dict[UUID, Decimal] = {}
    member_weighted_sums: dict[UUID, Decimal] = {}

    for member in active_members:
        subs = member_submissions.get(member.user_id, [])
        m_weight = sum((member.weight * s.weight for s in subs), ZERO)
        m_score_sum = sum((member.weight * s.weight * s.score for s in subs), ZERO)
        member_effective_weights[member.user_id] = m_weight
        member_weighted_sums[member.user_id] = m_score_sum
        total_weight += m_weight
        total_weighted_score += m_score_sum

    if total_weight <= ZERO:
        return None, _inactive_breakdowns(members, individual_scores, member_submissions)

    team_score = total_weighted_score / total_weight
    breakdowns: list[TeamMemberBreakdown] = []
    for member in members:
        subs = member_submissions.get(member.user_id, [])
        is_active = member.user_id in individual_scores
        if is_active:
            m_weight = member_effective_weights[member.user_id]
            share = m_weight / total_weight
            contribution = member_weighted_sums[member.user_id] / total_weight
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=share,
                    individual_score=individual_scores[member.user_id],
                    weighted_contribution=contribution,
                    submission_count=len(subs),
                    is_active=True,
                )
            )
        else:
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=ZERO,
                    individual_score=None,
                    weighted_contribution=None,
                    submission_count=len(subs),
                    is_active=False,
                )
            )
    return team_score, breakdowns


@register_team_strategy("sum")
def team_sum(
    members: Sequence[TeamMemberInfo],
    individual_scores: dict[UUID, Decimal],
    member_submissions: dict[UUID, list[SubmissionRecord]],
    rules: ScoringRules,
) -> tuple[Decimal | None, list[TeamMemberBreakdown]]:
    active_members = [m for m in members if m.user_id in individual_scores]
    if len(active_members) < rules.min_active_members_per_team:
        return None, _inactive_breakdowns(members, individual_scores, member_submissions)

    team_score = sum((individual_scores[m.user_id] for m in active_members), ZERO)
    abs_total = sum((abs(individual_scores[m.user_id]) for m in active_members), ZERO)

    breakdowns: list[TeamMemberBreakdown] = []
    for member in members:
        subs = member_submissions.get(member.user_id, [])
        if member.user_id in individual_scores:
            m_score = individual_scores[member.user_id]
            share = (
                abs(m_score) / abs_total if abs_total > ZERO else ONE / Decimal(len(active_members))
            )
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=share,
                    individual_score=m_score,
                    weighted_contribution=m_score,
                    submission_count=len(subs),
                    is_active=True,
                )
            )
        else:
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=ZERO,
                    individual_score=None,
                    weighted_contribution=None,
                    submission_count=len(subs),
                    is_active=False,
                )
            )
    return team_score, breakdowns


@register_team_strategy("best")
def team_best(
    members: Sequence[TeamMemberInfo],
    individual_scores: dict[UUID, Decimal],
    member_submissions: dict[UUID, list[SubmissionRecord]],
    rules: ScoringRules,
) -> tuple[Decimal | None, list[TeamMemberBreakdown]]:
    active_members = [m for m in members if m.user_id in individual_scores]
    if len(active_members) < rules.min_active_members_per_team:
        return None, _inactive_breakdowns(members, individual_scores, member_submissions)

    scores = [individual_scores[m.user_id] for m in active_members]
    team_score = min(scores) if rules.score_direction == "ASC" else max(scores)
    best_user_ids = {
        m.user_id for m in active_members if individual_scores[m.user_id] == team_score
    }

    breakdowns: list[TeamMemberBreakdown] = []
    for member in members:
        subs = member_submissions.get(member.user_id, [])
        if member.user_id in individual_scores:
            is_best = member.user_id in best_user_ids
            m_score = individual_scores[member.user_id]
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=ONE / Decimal(len(best_user_ids)) if is_best else ZERO,
                    individual_score=m_score,
                    weighted_contribution=m_score if is_best else ZERO,
                    submission_count=len(subs),
                    is_active=True,
                )
            )
        else:
            breakdowns.append(
                TeamMemberBreakdown(
                    user_id=member.user_id,
                    username=member.username,
                    display_name=member.display_name,
                    weight=member.weight,
                    effective_weight_share=ZERO,
                    individual_score=None,
                    weighted_contribution=None,
                    submission_count=len(subs),
                    is_active=False,
                )
            )
    return team_score, breakdowns


def _inactive_breakdowns(
    members: Sequence[TeamMemberInfo],
    individual_scores: dict[UUID, Decimal],
    member_submissions: dict[UUID, list[SubmissionRecord]],
) -> list[TeamMemberBreakdown]:
    return [
        TeamMemberBreakdown(
            user_id=m.user_id,
            username=m.username,
            display_name=m.display_name,
            weight=m.weight,
            effective_weight_share=ZERO,
            individual_score=individual_scores.get(m.user_id),
            weighted_contribution=None,
            submission_count=len(member_submissions.get(m.user_id, [])),
            is_active=m.user_id in individual_scores,
        )
        for m in members
    ]
