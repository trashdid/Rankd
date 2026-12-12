import type {
  GameConfig,
  IndividualStrategyName,
  ScoreDirection,
  TeamStrategyName,
} from "../types/api";

const INDIV_LABELS: Record<IndividualStrategyName, string> = {
  average: "Avg Individual",
  best: "Personal Best",
  sum: "Cumulative Sum",
  latest: "Latest Score",
};

const TEAM_LABELS: Record<TeamStrategyName, string> = {
  weighted_average: "Weighted Team Avg",
  unweighted_average: "Unweighted Team Avg",
  submission_weighted: "Submission-Weighted Avg",
  sum: "Team Sum",
  best: "Best Member",
};

export function isWeightedTeamStrategy(strategy: TeamStrategyName): boolean {
  return strategy === "weighted_average" || strategy === "submission_weighted";
}

export function formatRulesSummary(input: {
  score_direction: ScoreDirection;
  individual_strategy: IndividualStrategyName;
  teams_enabled: boolean;
  team_strategy: TeamStrategyName;
  config?: Pick<GameConfig, "elo_enabled" | "max_submissions_per_day">;
}): string {
  const dir = input.score_direction === "ASC" ? "Lower wins" : "Higher wins";
  const indiv = INDIV_LABELS[input.individual_strategy];
  const team = input.teams_enabled ? TEAM_LABELS[input.team_strategy] : "Solo-Only";
  const extras: string[] = [];
  if (input.config?.max_submissions_per_day) {
    extras.push(`${input.config.max_submissions_per_day}/day`);
  }
  if (input.config?.elo_enabled) {
    extras.push("Elo");
  }
  return [dir, indiv, team, ...extras].join(" · ");
}

export function formatFormulaPreview(input: {
  score_direction: ScoreDirection;
  individual_strategy: IndividualStrategyName;
  teams_enabled: boolean;
  team_strategy: TeamStrategyName;
  config: GameConfig;
}): { individual: string; team: string; moderation: string } {
  const { score_direction, individual_strategy, teams_enabled, team_strategy, config } = input;
  const dirText = score_direction === "ASC" ? "lowest" : "highest";

  let individual = "";
  switch (individual_strategy) {
    case "average":
      individual = `Player score = mean of all approved scores (${dirText} wins)`;
      break;
    case "best":
      individual = `Player score = ${score_direction === "ASC" ? "minimum" : "maximum"} approved score`;
      break;
    case "sum":
      individual = `Player score = sum of all approved scores (${dirText} wins)`;
      break;
    case "latest":
      individual = `Player score = most recent approved score (${dirText} wins)`;
      break;
  }
  if (config.min_submissions_per_player > 1) {
    individual += ` · requires ≥ ${config.min_submissions_per_player} submissions`;
  }

  let team = "Teams disabled (individual leaderboard only).";
  if (teams_enabled) {
    const inactiveClause = config.exclude_inactive_members
      ? "excluding 0-submission members"
      : score_direction === "DESC"
        ? "counting inactive members as 0"
        : "excluding inactive members (ASC)";
    switch (team_strategy) {
      case "weighted_average":
        team = `Team score = Σ(weight × player_score) / Σ(weight), ${inactiveClause}`;
        break;
      case "unweighted_average":
        team = `Team score = equal-weight mean of member scores, ${inactiveClause}`;
        break;
      case "submission_weighted":
        team = "Team score = Σ(member_weight × submission_score) / Σ(member_weight) across all team submissions";
        break;
      case "sum":
        team = "Team score = sum of active member scores";
        break;
      case "best":
        team = `Team score = ${dirText} active member score`;
        break;
    }
    team +=
      config.team_attribution_mode === "submission_snapshot"
        ? " · attributed to team at submission time"
        : " · attributed to current team roster";
  }

  const approveText = config.auto_approve ? "Auto-approved on submit" : "Requires admin approval";
  const editText =
    config.edit_window_hours > 0
      ? `${config.edit_window_hours}h player self-edit/delete window`
      : "Locked immediately on submit (admin edit only)";
  const limitText = config.max_submissions_per_day
    ? `Max ${config.max_submissions_per_day} submission${config.max_submissions_per_day === 1 ? "" : "s"}/day`
    : "Unlimited submissions/day";
  const eloText = config.elo_enabled
    ? `Daily multiplayer Elo enabled (${teams_enabled ? "individuals + teams" : "individuals"}, start ${config.elo_initial_rating}, K=${config.elo_k_factor})`
    : "Elo ratings disabled";

  return {
    individual,
    team,
    moderation: `${approveText} · ${editText} · ${limitText} · ${eloText}`,
  };
}

export function formatScore(value: string | number | null, decimals: number, unit: string): string {
  if (value === null || value === undefined) return "—";
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) return String(value);
  const formatted = num.toFixed(decimals);
  return unit ? `${formatted} ${unit}` : formatted;
}
