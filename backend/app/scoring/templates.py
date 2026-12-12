from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class GameTemplate:
    key: str
    name: str
    tagline: str
    best_for: str
    score_direction: str
    individual_strategy: str
    teams_enabled: bool
    team_strategy: str
    config: dict[str, Any] = field(default_factory=dict)


GAME_TEMPLATES: tuple[GameTemplate, ...] = (
    GameTemplate(
        key="squad_average",
        name="Squad Team Average",
        tagline="Higher wins · Avg Individual · Unweighted Team Avg",
        best_for="Balanced team competitions where every active member counts equally",
        score_direction="DESC",
        individual_strategy="average",
        teams_enabled=True,
        team_strategy="unweighted_average",
        config={
            "score_unit": "pts",
            "decimals": 2,
            "min_score": None,
            "max_score": None,
            "min_submissions_per_player": 1,
            "min_active_members_per_team": 1,
            "exclude_inactive_members": True,
            "team_attribution_mode": "current_roster",
            "edit_window_hours": 24,
            "auto_approve": True,
            "require_notes": False,
            "custom_fields": [],
        },
    ),
    GameTemplate(
        key="squad_weighted",
        name="Squad Weighted Average",
        tagline="Higher wins · Avg Individual · Weighted Team Avg",
        best_for="Team competitions where player averages are weighted by tier or role",
        score_direction="DESC",
        individual_strategy="average",
        teams_enabled=True,
        team_strategy="weighted_average",
        config={
            "score_unit": "pts",
            "decimals": 2,
            "min_score": None,
            "max_score": None,
            "min_submissions_per_player": 1,
            "min_active_members_per_team": 1,
            "exclude_inactive_members": True,
            "team_attribution_mode": "current_roster",
            "edit_window_hours": 24,
            "auto_approve": True,
            "require_notes": False,
            "custom_fields": [],
        },
    ),
    GameTemplate(
        key="high_score",
        name="Arcade / High Score",
        tagline="Higher wins · Personal Best · Sum of Team Bests",
        best_for="Classic personal-best score chasing (solo or team)",
        score_direction="DESC",
        individual_strategy="best",
        teams_enabled=True,
        team_strategy="sum",
        config={
            "score_unit": "pts",
            "decimals": 0,
            "min_score": 0,
            "max_score": None,
            "min_submissions_per_player": 1,
            "min_active_members_per_team": 1,
            "exclude_inactive_members": True,
            "team_attribution_mode": "current_roster",
            "edit_window_hours": 24,
            "auto_approve": True,
            "require_notes": False,
            "custom_fields": [],
        },
    ),
    GameTemplate(
        key="time_trial",
        name="Time Trial / Low-Score Wins",
        tagline="Lower wins · Fastest Time · Unweighted Team Avg",
        best_for="Speedruns, racing lap times, and golf or stroke games",
        score_direction="ASC",
        individual_strategy="best",
        teams_enabled=True,
        team_strategy="unweighted_average",
        config={
            "score_unit": "sec",
            "decimals": 2,
            "min_score": 0,
            "max_score": None,
            "min_submissions_per_player": 1,
            "min_active_members_per_team": 1,
            "exclude_inactive_members": True,
            "team_attribution_mode": "current_roster",
            "edit_window_hours": 24,
            "auto_approve": True,
            "require_notes": False,
            "custom_fields": [],
        },
    ),
    GameTemplate(
        key="season_points",
        name="Season Points / Cumulative",
        tagline="Higher wins · Cumulative Individual · Cumulative Team",
        best_for="Ongoing leagues where every match adds points to the season total",
        score_direction="DESC",
        individual_strategy="sum",
        teams_enabled=True,
        team_strategy="sum",
        config={
            "score_unit": "pts",
            "decimals": 0,
            "min_score": None,
            "max_score": None,
            "min_submissions_per_player": 1,
            "min_active_members_per_team": 1,
            "exclude_inactive_members": True,
            "team_attribution_mode": "current_roster",
            "edit_window_hours": 24,
            "auto_approve": True,
            "require_notes": False,
            "custom_fields": [],
        },
    ),
    GameTemplate(
        key="tournament",
        name="Moderated Tournament",
        tagline="Higher wins · Avg Individual · Admin Approval Required",
        best_for="High-stakes events needing score verification and locked submissions",
        score_direction="DESC",
        individual_strategy="average",
        teams_enabled=True,
        team_strategy="unweighted_average",
        config={
            "score_unit": "pts",
            "decimals": 2,
            "min_score": None,
            "max_score": None,
            "min_submissions_per_player": 1,
            "min_active_members_per_team": 1,
            "exclude_inactive_members": True,
            "team_attribution_mode": "current_roster",
            "edit_window_hours": 0,
            "auto_approve": False,
            "require_notes": True,
            "custom_fields": [],
        },
    ),
    GameTemplate(
        key="custom",
        name="Fully Custom",
        tagline="Configure every scoring, team, validation, and moderation rule",
        best_for="Any bespoke game ruleset with live formula preview",
        score_direction="DESC",
        individual_strategy="average",
        teams_enabled=True,
        team_strategy="unweighted_average",
        config={
            "score_unit": "pts",
            "decimals": 2,
            "min_score": None,
            "max_score": None,
            "min_submissions_per_player": 1,
            "min_active_members_per_team": 1,
            "exclude_inactive_members": True,
            "team_attribution_mode": "current_roster",
            "edit_window_hours": 24,
            "auto_approve": True,
            "require_notes": False,
            "custom_fields": [],
        },
    ),
)

_TEMPLATE_BY_KEY: dict[str, GameTemplate] = {t.key: t for t in GAME_TEMPLATES}


def get_template(key: str) -> GameTemplate | None:
    return _TEMPLATE_BY_KEY.get(key)
