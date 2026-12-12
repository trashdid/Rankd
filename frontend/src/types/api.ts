export type ScoreDirection = "DESC" | "ASC";
export type IndividualStrategyName = "average" | "best" | "sum" | "latest";
export type TeamStrategyName =
  | "weighted_average"
  | "unweighted_average"
  | "submission_weighted"
  | "sum"
  | "best";
export type TeamAttributionMode = "current_roster" | "submission_snapshot";
export type Timeframe = "day" | "week" | "month" | "all";
export type SubmissionStatus = "approved" | "pending" | "rejected";

export interface CustomFieldDef {
  key: string;
  label: string;
  field_type: "text" | "number" | "select";
  required: boolean;
  options: string[];
}

export interface GameConfig {
  score_unit: string;
  decimals: number;
  min_score: string | number | null;
  max_score: string | number | null;
  min_submissions_per_player: number;
  min_active_members_per_team: number;
  exclude_inactive_members: boolean;
  team_attribution_mode: TeamAttributionMode;
  edit_window_hours: number;
  auto_approve: boolean;
  require_notes: boolean;
  max_submissions_per_day: number | null;
  elo_enabled: boolean;
  elo_initial_rating: number;
  elo_k_factor: number;
  custom_fields: CustomFieldDef[];
}

export interface GameTemplate {
  key: string;
  name: string;
  tagline: string;
  best_for: string;
  score_direction: ScoreDirection;
  individual_strategy: IndividualStrategyName;
  teams_enabled: boolean;
  team_strategy: TeamStrategyName;
  config: GameConfig;
}

export interface Game {
  id: string;
  slug: string;
  name: string;
  description: string;
  template_key: string;
  score_direction: ScoreDirection;
  individual_strategy: IndividualStrategyName;
  teams_enabled: boolean;
  team_strategy: TeamStrategyName;
  config: GameConfig;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface GameCreateInput {
  slug: string;
  name: string;
  description: string;
  template_key: string;
  score_direction: ScoreDirection;
  individual_strategy: IndividualStrategyName;
  teams_enabled: boolean;
  team_strategy: TeamStrategyName;
  config: GameConfig;
  is_active: boolean;
}

export interface User {
  id: string;
  username: string;
  display_name: string;
  email: string;
  is_admin: boolean;
}

export interface AuthMeResponse {
  user: User | null;
  dev_auth_bypass: boolean;
  oidc_configured: boolean;
}

export interface LogoutResponse {
  logout_url: string | null;
}

export interface DevPersona {
  id: string;
  username: string;
  display_name: string;
  is_admin: boolean;
}

export interface TeamMember {
  id: string;
  team_id: string;
  game_id: string;
  user_id: string;
  username: string;
  display_name: string;
  weight: string;
  joined_at: string;
}

export interface Team {
  id: string;
  game_id: string;
  name: string;
  created_at: string;
  members: TeamMember[];
}

export interface Submission {
  id: string;
  game_id: string;
  game_slug: string;
  game_name: string;
  score_unit: string;
  decimals: number;
  user_id: string;
  username: string;
  display_name: string;
  team_id: string | null;
  team_name: string | null;
  score: string;
  weight: string;
  extra_data: Record<string, unknown>;
  notes: string | null;
  status: SubmissionStatus;
  played_at: string;
  created_at: string;
  updated_at: string;
  can_edit: boolean;
  edit_window_expires_at: string | null;
}

export interface ContributingSubmission {
  submission_id: string;
  score: string;
  played_at: string;
  notes: string | null;
  extra_data: Record<string, unknown>;
}

export interface IndividualEntry {
  rank: number;
  user_id: string;
  username: string;
  display_name: string;
  team_id: string | null;
  team_name: string | null;
  score: string;
  submission_count: number;
  submissions: ContributingSubmission[];
}

export interface TeamMemberBreakdown {
  user_id: string;
  username: string;
  display_name: string;
  weight: string;
  effective_weight_share: string;
  individual_score: string | null;
  weighted_contribution: string | null;
  submission_count: number;
  is_active: boolean;
}

export interface TeamEntry {
  rank: number | null;
  team_id: string;
  team_name: string;
  score: string | null;
  active_member_count: number;
  total_member_count: number;
  submission_count: number;
  members: TeamMemberBreakdown[];
}

export interface LeaderboardResponse {
  game: Game;
  timeframe: Timeframe;
  individuals: IndividualEntry[];
  teams: TeamEntry[];
  unranked_teams: TeamEntry[];
}

export interface EloDayEvent {
  day: string;
  daily_score: string;
  daily_rank: number;
  participant_count: number;
  rating_before: string;
  rating_after: string;
  delta: string;
}

export interface EloIndividualEntry {
  rank: number;
  user_id: string;
  username: string;
  display_name: string;
  team_id: string | null;
  team_name: string | null;
  rating: string;
  delta: string;
  peak_rating: string;
  rated_days: number;
  daily_wins: number;
  history: EloDayEvent[];
}

export interface EloTeamEntry {
  rank: number | null;
  team_id: string;
  team_name: string;
  rating: string;
  delta: string;
  peak_rating: string;
  rated_days: number;
  daily_wins: number;
  history: EloDayEvent[];
}

export interface EloLeaderboardResponse {
  game: Game;
  initial_rating: number;
  k_factor: number;
  total_rated_individual_days: number;
  total_rated_team_days: number;
  individuals: EloIndividualEntry[];
  teams: EloTeamEntry[];
  unranked_teams: EloTeamEntry[];
}
