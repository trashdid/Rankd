import {
  Check,
  ChevronDown,
  ChevronRight,
  Gamepad2,
  Pencil,
  Plus,
  Save,
  ShieldAlert,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import { ApiError } from "../api/client";
import {
  useAdminAssignMember,
  useAdminCreateGame,
  useAdminCreateTeam,
  useAdminDeleteGame,
  useAdminDeleteSubmission,
  useAdminDeleteTeam,
  useAdminGames,
  useAdminRemoveMember,
  useAdminSubmissions,
  useAdminTeams,
  useAdminUpdateGame,
  useAdminUpdateMemberWeight,
  useAdminUpdateSubmission,
  useAdminUsers,
  useAuthMe,
  useGameTemplates,
} from "../api/hooks";
import type {
  CustomFieldDef,
  Game,
  GameConfig,
  GameCreateInput,
  GameTemplate,
  IndividualStrategyName,
  ScoreDirection,
  SubmissionStatus,
  TeamAttributionMode,
  TeamStrategyName,
} from "../types/api";
import {
  formatFormulaPreview,
  formatRulesSummary,
  formatScore,
  isWeightedTeamStrategy,
} from "../utils/rules";

const DEFAULT_CONFIG: GameConfig = {
  score_unit: "pts",
  decimals: 2,
  min_score: null,
  max_score: null,
  min_submissions_per_player: 1,
  min_active_members_per_team: 1,
  exclude_inactive_members: true,
  team_attribution_mode: "current_roster",
  edit_window_hours: 24,
  auto_approve: true,
  require_notes: false,
  max_submissions_per_day: null,
  elo_enabled: false,
  elo_initial_rating: 1200,
  elo_k_factor: 32,
  custom_fields: [],
};

function slugify(name: string): string {
  return name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);
}

export function AdminPage() {
  const { data: auth } = useAuthMe();
  const isAdmin = Boolean(auth?.user?.is_admin);
  const [tab, setTab] = useState<"games" | "teams" | "moderation">("games");

  if (!isAdmin) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-rose-500/30 bg-rose-950/30 p-8 text-center">
        <ShieldAlert className="mx-auto mb-3 h-8 w-8 text-rose-400" />
        <h1 className="text-xl font-bold text-white">Admin Access Required</h1>
        <p className="mt-2 text-sm text-slate-300">
          You must belong to the configured identity provider admin group to manage games, teams,
          and moderation.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Admin Control Panel</h1>
          <p className="text-sm text-slate-400">
            Configure games from templates or custom rules, manage team rosters, and moderate
            submissions.
          </p>
        </div>

        <div className="inline-flex rounded-xl border border-slate-800 bg-slate-900 p-1">
          {(
            [
              { id: "games", label: "Games & Builder", icon: Gamepad2 },
              { id: "teams", label: "Teams & Rosters", icon: Users },
              { id: "moderation", label: "Moderation", icon: ShieldAlert },
            ] as const
          ).map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-medium transition ${
                tab === id
                  ? "bg-indigo-600 text-white"
                  : "text-slate-400 hover:bg-slate-800 hover:text-white"
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </div>
      </div>

      {tab === "games" && <GamesBuilderTab />}
      {tab === "teams" && <TeamsRostersTab />}
      {tab === "moderation" && <ModerationTab />}
    </div>
  );
}

function fieldKeyify(label: string): string {
  return label
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 40);
}

function GamesBuilderTab() {
  const { data: templates } = useGameTemplates();
  const { data: games } = useAdminGames(true);
  const createGame = useAdminCreateGame();
  const updateGame = useAdminUpdateGame();
  const deleteGame = useAdminDeleteGame();

  const formSectionRef = useRef<HTMLElement | null>(null);

  const [editingGameId, setEditingGameId] = useState<string | null>(null);
  const [editingOriginalSlug, setEditingOriginalSlug] = useState<string | null>(null);
  const [selectedTemplate, setSelectedTemplate] = useState<string>("squad_average");
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [direction, setDirection] = useState<ScoreDirection>("DESC");
  const [indivStrategy, setIndivStrategy] = useState<IndividualStrategyName>("average");
  const [teamsEnabled, setTeamsEnabled] = useState(true);
  const [teamStrategy, setTeamStrategy] = useState<TeamStrategyName>("unweighted_average");
  const [isActive, setIsActive] = useState(true);
  const [config, setConfig] = useState<GameConfig>(DEFAULT_CONFIG);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const isEditing = editingGameId !== null;
  const weightedScoringEnabled = isWeightedTeamStrategy(teamStrategy);

  const resetForm = () => {
    setEditingGameId(null);
    setEditingOriginalSlug(null);
    setSelectedTemplate("squad_average");
    setName("");
    setSlug("");
    setSlugTouched(false);
    setDescription("");
    setDirection("DESC");
    setIndivStrategy("average");
    setTeamsEnabled(true);
    setTeamStrategy("unweighted_average");
    setIsActive(true);
    setConfig({ ...DEFAULT_CONFIG, custom_fields: [] });
    setAdvancedOpen(false);
    setErrorMsg(null);
  };

  const startEditGame = (game: Game) => {
    setEditingGameId(game.id);
    setEditingOriginalSlug(game.slug);
    setSelectedTemplate(game.template_key || "custom");
    setName(game.name);
    setSlug(game.slug);
    setSlugTouched(true);
    setDescription(game.description);
    setDirection(game.score_direction);
    setIndivStrategy(game.individual_strategy);
    setTeamsEnabled(game.teams_enabled);
    setTeamStrategy(game.team_strategy);
    setIsActive(game.is_active);
    const mergedConfig: GameConfig = {
      ...DEFAULT_CONFIG,
      ...game.config,
      custom_fields: (game.config.custom_fields ?? []).map((f) => ({
        ...f,
        options: [...f.options],
      })),
    };
    setConfig(mergedConfig);
    setAdvancedOpen(
      mergedConfig.min_score !== null ||
        mergedConfig.max_score !== null ||
        mergedConfig.min_submissions_per_player > 1 ||
        mergedConfig.min_active_members_per_team > 1 ||
        mergedConfig.custom_fields.length > 0
    );
    setErrorMsg(null);
    setSuccessMsg(null);
    formSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const applyTemplate = (tpl: GameTemplate) => {
    setSelectedTemplate(tpl.key);
    setDirection(tpl.score_direction);
    setIndivStrategy(tpl.individual_strategy);
    setTeamsEnabled(tpl.teams_enabled);
    setTeamStrategy(tpl.team_strategy);
    setConfig({
      ...DEFAULT_CONFIG,
      ...tpl.config,
      custom_fields: (tpl.config.custom_fields ?? []).map((f) => ({
        ...f,
        options: [...f.options],
      })),
    });
    setErrorMsg(null);
  };

  const updateCustomField = (index: number, patch: Partial<CustomFieldDef>) => {
    setConfig((prev) => ({
      ...prev,
      custom_fields: prev.custom_fields.map((field, idx) =>
        idx === index ? { ...field, ...patch } : field
      ),
    }));
  };

  const addCustomField = () => {
    setConfig((prev) => ({
      ...prev,
      custom_fields: [
        ...prev.custom_fields,
        {
          key: `field_${prev.custom_fields.length + 1}`,
          label: "",
          field_type: "text",
          required: false,
          options: [],
        },
      ],
    }));
  };

  const removeCustomField = (index: number) => {
    setConfig((prev) => ({
      ...prev,
      custom_fields: prev.custom_fields.filter((_, idx) => idx !== index),
    }));
  };

  const formula = formatFormulaPreview({
    score_direction: direction,
    individual_strategy: indivStrategy,
    teams_enabled: teamsEnabled,
    team_strategy: teamStrategy,
    config,
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    if (
      config.min_score !== null &&
      config.max_score !== null &&
      Number(config.min_score) > Number(config.max_score)
    ) {
      setErrorMsg("Minimum score cannot exceed maximum score.");
      return;
    }

    const sanitizedCustomFields: CustomFieldDef[] = config.custom_fields.map((f) => ({
      key: (f.key.trim() || fieldKeyify(f.label)).toLowerCase(),
      label: f.label.trim(),
      field_type: f.field_type,
      required: f.required,
      options:
        f.field_type === "select"
          ? f.options.map((o) => o.trim()).filter(Boolean)
          : [],
    }));

    const payload: GameCreateInput = {
      name: name.trim(),
      slug: (slug.trim() || slugify(name)).toLowerCase(),
      description: description.trim(),
      template_key: selectedTemplate,
      score_direction: direction,
      individual_strategy: indivStrategy,
      teams_enabled: teamsEnabled,
      team_strategy: teamStrategy,
      config: {
        ...config,
        custom_fields: sanitizedCustomFields,
      },
      is_active: isEditing ? isActive : true,
    };

    try {
      if (isEditing && editingGameId) {
        await updateGame.mutateAsync({ id: editingGameId, payload });
        setSuccessMsg(`Saved settings for "${payload.name}"!`);
        resetForm();
      } else {
        await createGame.mutateAsync(payload);
        setName("");
        setSlug("");
        setSlugTouched(false);
        setDescription("");
        setSuccessMsg(`Created game "${payload.name}"!`);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.detail
          : isEditing
            ? "Failed to update game settings."
            : "Failed to create game."
      );
    }
  };

  return (
    <div className="space-y-8">
      {/* Step 1: Template Cards */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          {isEditing
            ? "Optional — Apply a Template Preset to This Game"
            : "Step 1 — Choose a Game Template or Fully Custom"}
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {(templates ?? []).map((tpl) => {
            const active = selectedTemplate === tpl.key;
            return (
              <button
                key={tpl.key}
                type="button"
                onClick={() => applyTemplate(tpl)}
                className={`rounded-xl border p-4 text-left transition ${
                  active
                    ? "border-indigo-500 bg-indigo-500/10 ring-1 ring-indigo-500/40"
                    : "border-slate-800 bg-slate-900/60 hover:border-slate-700"
                }`}
              >
                <div className="font-semibold text-white">{tpl.name}</div>
                <div className="mt-1 text-xs font-medium text-indigo-300">{tpl.tagline}</div>
                <p className="mt-2 text-xs text-slate-400">{tpl.best_for}</p>
              </button>
            );
          })}
        </div>
      </section>

      {/* Step 2: Customize Rules + Live Formula Preview */}
      <section
        ref={formSectionRef}
        className={`rounded-2xl border p-6 transition ${
          isEditing
            ? "border-indigo-500/50 bg-slate-900/80 ring-1 ring-indigo-500/20"
            : "border-slate-800 bg-slate-900/60"
        }`}
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
              {isEditing
                ? `Edit Game Settings — ${name || "Untitled"}`
                : "Step 2 — Configure Rules & Save Game"}
            </h2>
            {isEditing && (
              <span className="rounded-full bg-indigo-500/20 px-2.5 py-0.5 text-xs font-medium text-indigo-300 ring-1 ring-indigo-500/40">
                Editing
              </span>
            )}
          </div>
          {isEditing && (
            <button
              type="button"
              onClick={resetForm}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-600 hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
              Cancel Edit
            </button>
          )}
        </div>

        <form onSubmit={handleSubmit} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Game Name</label>
              <input
                required
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (!slugTouched) setSlug(slugify(e.target.value));
                }}
                placeholder="e.g. Friday Night Darts"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                URL Slug (lowercase, hyphens)
              </label>
              <input
                required
                pattern="^[a-z0-9-]+$"
                value={slug}
                onChange={(e) => {
                  setSlugTouched(true);
                  setSlug(e.target.value);
                }}
                placeholder="friday-night-darts"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white"
              />
              {isEditing && editingOriginalSlug && slug.trim() !== editingOriginalSlug && (
                <p className="mt-1 text-xs text-amber-300">
                  Changing the slug updates this game&apos;s URL from{" "}
                  <code className="font-mono">/games/{editingOriginalSlug}</code> to{" "}
                  <code className="font-mono">/games/{slug.trim() || "…"}</code>.
                </p>
              )}
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Description</label>
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional description shown on the leaderboard header"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Direction</label>
              <select
                value={direction}
                onChange={(e) => setDirection(e.target.value as ScoreDirection)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                <option value="DESC">Higher Wins (DESC)</option>
                <option value="ASC">Lower Wins (ASC)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Individual Strategy
              </label>
              <select
                value={indivStrategy}
                onChange={(e) => setIndivStrategy(e.target.value as IndividualStrategyName)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                <option value="average">Average</option>
                <option value="best">Personal Best</option>
                <option value="sum">Cumulative Sum</option>
                <option value="latest">Latest Score</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Team Mode</label>
              <select
                value={teamsEnabled ? "enabled" : "solo"}
                onChange={(e) => setTeamsEnabled(e.target.value === "enabled")}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                <option value="enabled">Teams Enabled</option>
                <option value="solo">Solo Only</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Team Strategy</label>
              <select
                disabled={!teamsEnabled}
                value={teamStrategy}
                onChange={(e) => setTeamStrategy(e.target.value as TeamStrategyName)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-40"
              >
                {weightedScoringEnabled ? (
                  <>
                    <option value="weighted_average">Weighted Team Average</option>
                    <option value="submission_weighted">Submission-Weighted Average</option>
                  </>
                ) : (
                  <>
                    <option value="unweighted_average">Unweighted Team Average</option>
                    <option value="sum">Sum of Members</option>
                    <option value="best">Best Member</option>
                  </>
                )}
              </select>
            </div>
          </div>

          {teamsEnabled && (
            <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-4 py-3">
              <label className="inline-flex items-center gap-2 text-sm text-slate-200">
                <input
                  type="checkbox"
                  checked={weightedScoringEnabled}
                  onChange={(e) => {
                    if (e.target.checked) {
                      setTeamStrategy("weighted_average");
                    } else {
                      setTeamStrategy("unweighted_average");
                    }
                  }}
                  className="rounded border-slate-600 bg-slate-950 text-indigo-600"
                />
                <span>Enable weighted team scoring (optional)</span>
              </label>
              <p className="mt-1 text-xs text-slate-400">
                Off by default: all active team members contribute equally. Enable to assign custom
                per-member weights.
              </p>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Score Unit</label>
              <input
                value={config.score_unit}
                onChange={(e) => setConfig({ ...config, score_unit: e.target.value })}
                placeholder="pts / sec"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Decimals</label>
              <input
                type="number"
                min={0}
                max={4}
                value={config.decimals}
                onChange={(e) => setConfig({ ...config, decimals: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Self-Edit Window (hours)
              </label>
              <input
                type="number"
                min={0}
                max={720}
                value={config.edit_window_hours}
                onChange={(e) =>
                  setConfig({ ...config, edit_window_hours: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Team Attribution
              </label>
              <select
                disabled={!teamsEnabled}
                value={config.team_attribution_mode}
                onChange={(e) =>
                  setConfig({
                    ...config,
                    team_attribution_mode: e.target.value as TeamAttributionMode,
                  })
                }
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-40"
              >
                <option value="current_roster">Current Roster</option>
                <option value="submission_snapshot">Submission Snapshot</option>
              </select>
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="inline-flex items-center gap-2 text-sm font-medium text-slate-200">
                <input
                  type="checkbox"
                  checked={config.elo_enabled}
                  onChange={(e) => setConfig({ ...config, elo_enabled: e.target.checked })}
                  className="rounded border-slate-600 bg-slate-950 text-indigo-600"
                />
                <span>Enable daily multiplayer Elo skill ratings</span>
              </label>
              <span className="text-xs text-slate-400">
                Tracks {teamsEnabled ? "both individuals and teams" : "individuals"} across daily
                sessions
              </span>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Max Submissions / Day
                </label>
                <input
                  type="number"
                  min={1}
                  max={100}
                  placeholder="Unlimited"
                  value={config.max_submissions_per_day ?? ""}
                  onChange={(e) =>
                    setConfig({
                      ...config,
                      max_submissions_per_day:
                        e.target.value.trim() === "" ? null : Number(e.target.value),
                    })
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Initial Elo Rating
                </label>
                <input
                  type="number"
                  min={100}
                  max={5000}
                  disabled={!config.elo_enabled}
                  value={config.elo_initial_rating}
                  onChange={(e) =>
                    setConfig({ ...config, elo_initial_rating: Number(e.target.value) })
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-40"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Elo K-Factor
                </label>
                <input
                  type="number"
                  min={4}
                  max={128}
                  disabled={!config.elo_enabled}
                  value={config.elo_k_factor}
                  onChange={(e) => setConfig({ ...config, elo_k_factor: Number(e.target.value) })}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-40"
                />
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-6 text-sm text-slate-300">
            <label className="inline-flex items-center gap-2">
              <input
                type="checkbox"
                checked={config.auto_approve}
                onChange={(e) => setConfig({ ...config, auto_approve: e.target.checked })}
                className="rounded border-slate-600 bg-slate-950 text-indigo-600"
              />
              Auto-approve submissions
            </label>
            <label className="inline-flex items-center gap-2">
              <input
                type="checkbox"
                checked={config.exclude_inactive_members}
                onChange={(e) =>
                  setConfig({ ...config, exclude_inactive_members: e.target.checked })
                }
                className="rounded border-slate-600 bg-slate-950 text-indigo-600"
              />
              Exclude inactive (0-submission) team members
            </label>
            <label className="inline-flex items-center gap-2">
              <input
                type="checkbox"
                checked={config.require_notes}
                onChange={(e) => setConfig({ ...config, require_notes: e.target.checked })}
                className="rounded border-slate-600 bg-slate-950 text-indigo-600"
              />
              Require notes on submit
            </label>
            {isEditing && (
              <label className="inline-flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                  className="rounded border-slate-600 bg-slate-950 text-indigo-600"
                />
                Game active (visible on leaderboards)
              </label>
            )}
          </div>

          {/* Advanced Validation, Qualification & Custom Fields */}
          <div className="rounded-xl border border-slate-800 bg-slate-950/60">
            <button
              type="button"
              onClick={() => setAdvancedOpen((prev) => !prev)}
              className="flex w-full items-center justify-between px-4 py-3 text-left text-xs font-semibold uppercase tracking-wider text-slate-300 transition hover:text-white"
            >
              <span>
                Advanced Validation, Qualification &amp; Custom Fields
                {config.custom_fields.length > 0
                  ? ` (${config.custom_fields.length} custom field${
                      config.custom_fields.length === 1 ? "" : "s"
                    })`
                  : ""}
              </span>
              {advancedOpen ? (
                <ChevronDown className="h-4 w-4 text-slate-400" />
              ) : (
                <ChevronRight className="h-4 w-4 text-slate-400" />
              )}
            </button>

            {advancedOpen && (
              <div className="space-y-4 border-t border-slate-800 p-4">
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      Minimum Score
                    </label>
                    <input
                      type="number"
                      step="any"
                      placeholder="No minimum"
                      value={config.min_score ?? ""}
                      onChange={(e) =>
                        setConfig({
                          ...config,
                          min_score: e.target.value.trim() === "" ? null : e.target.value.trim(),
                        })
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      Maximum Score
                    </label>
                    <input
                      type="number"
                      step="any"
                      placeholder="No maximum"
                      value={config.max_score ?? ""}
                      onChange={(e) =>
                        setConfig({
                          ...config,
                          max_score: e.target.value.trim() === "" ? null : e.target.value.trim(),
                        })
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      Min Submissions / Player
                    </label>
                    <input
                      type="number"
                      min={1}
                      max={1000}
                      value={config.min_submissions_per_player}
                      onChange={(e) =>
                        setConfig({
                          ...config,
                          min_submissions_per_player: Math.max(1, Number(e.target.value) || 1),
                        })
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      Min Active Members / Team
                    </label>
                    <input
                      type="number"
                      min={1}
                      max={100}
                      disabled={!teamsEnabled}
                      value={config.min_active_members_per_team}
                      onChange={(e) =>
                        setConfig({
                          ...config,
                          min_active_members_per_team: Math.max(1, Number(e.target.value) || 1),
                        })
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-40"
                    />
                  </div>
                </div>

                <div className="space-y-2.5 border-t border-slate-800/80 pt-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Custom Submission Fields
                    </span>
                    <button
                      type="button"
                      onClick={addCustomField}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs font-medium text-slate-200 transition hover:border-indigo-500 hover:text-white"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Add Field
                    </button>
                  </div>

                  {config.custom_fields.length === 0 ? (
                    <p className="text-xs text-slate-500">
                      No custom fields configured. Add fields to capture extra metadata (e.g. map,
                      difficulty, vehicle) on every submission.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {config.custom_fields.map((field, idx) => (
                        <div
                          key={idx}
                          className="grid gap-2 rounded-lg border border-slate-800 bg-slate-900/60 p-3 sm:grid-cols-12 sm:items-end"
                        >
                          <div className="sm:col-span-3">
                            <label className="mb-1 block text-[11px] text-slate-400">Label</label>
                            <input
                              required
                              value={field.label}
                              onChange={(e) => {
                                const nextLabel = e.target.value;
                                updateCustomField(idx, {
                                  label: nextLabel,
                                  key: field.key.startsWith("field_")
                                    ? fieldKeyify(nextLabel) || field.key
                                    : field.key,
                                });
                              }}
                              placeholder="e.g. Map"
                              className="w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
                            />
                          </div>
                          <div className="sm:col-span-3">
                            <label className="mb-1 block text-[11px] text-slate-400">
                              Key (a-z, 0-9, _)
                            </label>
                            <input
                              required
                              pattern="^[a-z0-9_]+$"
                              value={field.key}
                              onChange={(e) =>
                                updateCustomField(idx, { key: e.target.value.toLowerCase() })
                              }
                              className="w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
                            />
                          </div>
                          <div className="sm:col-span-2">
                            <label className="mb-1 block text-[11px] text-slate-400">Type</label>
                            <select
                              value={field.field_type}
                              onChange={(e) =>
                                updateCustomField(idx, {
                                  field_type: e.target.value as CustomFieldDef["field_type"],
                                })
                              }
                              className="w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                            >
                              <option value="text">Text</option>
                              <option value="number">Number</option>
                              <option value="select">Select</option>
                            </select>
                          </div>
                          <div className="sm:col-span-3">
                            {field.field_type === "select" ? (
                              <>
                                <label className="mb-1 block text-[11px] text-slate-400">
                                  Options (comma-separated)
                                </label>
                                <input
                                  value={field.options.join(", ")}
                                  onChange={(e) =>
                                    updateCustomField(idx, {
                                      options: e.target.value.split(",").map((s) => s.trim()),
                                    })
                                  }
                                  placeholder="Easy, Normal, Hard"
                                  className="w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
                                />
                              </>
                            ) : (
                              <label className="inline-flex items-center gap-1.5 pb-1.5 text-xs text-slate-300">
                                <input
                                  type="checkbox"
                                  checked={field.required}
                                  onChange={(e) =>
                                    updateCustomField(idx, { required: e.target.checked })
                                  }
                                  className="rounded border-slate-600 bg-slate-950 text-indigo-600"
                                />
                                Required
                              </label>
                            )}
                          </div>
                          <div className="flex items-center justify-end gap-2 sm:col-span-1">
                            {field.field_type === "select" && (
                              <label
                                title="Required"
                                className="inline-flex items-center text-xs text-slate-300"
                              >
                                <input
                                  type="checkbox"
                                  checked={field.required}
                                  onChange={(e) =>
                                    updateCustomField(idx, { required: e.target.checked })
                                  }
                                  className="rounded border-slate-600 bg-slate-950 text-indigo-600"
                                />
                              </label>
                            )}
                            <button
                              type="button"
                              onClick={() => removeCustomField(idx)}
                              title="Remove custom field"
                              className="rounded p-1.5 text-slate-400 hover:bg-rose-950 hover:text-rose-300"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Live Formula Preview */}
          <div className="rounded-xl border border-indigo-500/30 bg-indigo-950/30 p-4 text-xs">
            <div className="mb-1.5 font-semibold uppercase tracking-wider text-indigo-300">
              Live Formula Preview
            </div>
            <ul className="space-y-1 text-slate-200">
              <li>
                <span className="font-semibold text-indigo-200">Individual:</span>{" "}
                {formula.individual}
              </li>
              <li>
                <span className="font-semibold text-emerald-200">Team:</span> {formula.team}
              </li>
              <li>
                <span className="font-semibold text-amber-200">Moderation:</span>{" "}
                {formula.moderation}
              </li>
            </ul>
          </div>

          {errorMsg && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-sm text-rose-200">
              {errorMsg}
            </div>
          )}
          {successMsg && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/50 px-3 py-2 text-sm text-emerald-200">
              {successMsg}
            </div>
          )}

          <div className="flex items-center justify-end gap-3">
            {isEditing && (
              <button
                type="button"
                onClick={resetForm}
                className="rounded-lg border border-slate-700 bg-slate-950 px-4 py-2.5 text-sm font-medium text-slate-300 transition hover:border-slate-600 hover:text-white"
              >
                Cancel
              </button>
            )}
            <button
              type="submit"
              disabled={createGame.isPending || updateGame.isPending}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
            >
              {isEditing ? (
                <>
                  <Save className="h-4 w-4" />
                  {updateGame.isPending ? "Saving…" : "Save Changes"}
                </>
              ) : (
                <>
                  <Plus className="h-4 w-4" />
                  {createGame.isPending ? "Creating…" : "Create Game"}
                </>
              )}
            </button>
          </div>
        </form>
      </section>

      {/* Existing Games */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          Configured Games ({games?.length ?? 0})
        </h2>
        <div className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-slate-900/60">
          {(games ?? []).map((g) => {
            const isBeingEdited = editingGameId === g.id;
            return (
              <div
                key={g.id}
                className={`flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm transition ${
                  isBeingEdited ? "bg-indigo-500/10" : ""
                }`}
              >
                <div>
                  <div className="font-semibold text-white">
                    {g.name}{" "}
                    <span className="ml-1 font-mono text-xs text-slate-400">/{g.slug}</span>
                    {isBeingEdited && (
                      <span className="ml-2 rounded-full bg-indigo-500/20 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
                        Editing
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400">{formatRulesSummary(g)}</div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => (isBeingEdited ? resetForm() : startEditGame(g))}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      isBeingEdited
                        ? "bg-indigo-600 text-white"
                        : "bg-slate-800 text-slate-200 hover:bg-indigo-600 hover:text-white"
                    }`}
                    title="Edit all game settings"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                    {isBeingEdited ? "Editing" : "Edit"}
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      updateGame.mutate({
                        id: g.id,
                        payload: {
                          config: {
                            ...g.config,
                            elo_enabled: !g.config.elo_enabled,
                          },
                        },
                      })
                    }
                    className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                      g.config.elo_enabled
                        ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/30"
                        : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                    }`}
                    title="Toggle Elo skill ratings"
                  >
                    {g.config.elo_enabled ? "Elo On" : "Elo Off"}
                  </button>
                  {g.teams_enabled && (
                    <button
                      type="button"
                      onClick={() =>
                        updateGame.mutate({
                          id: g.id,
                          payload: {
                            team_strategy: isWeightedTeamStrategy(g.team_strategy)
                              ? "unweighted_average"
                              : "weighted_average",
                          },
                        })
                      }
                      className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                        isWeightedTeamStrategy(g.team_strategy)
                          ? "bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-500/30"
                          : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                      }`}
                      title="Toggle weighted team scoring"
                    >
                      {isWeightedTeamStrategy(g.team_strategy) ? "Weighted" : "Unweighted"}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      updateGame.mutate({ id: g.id, payload: { is_active: !g.is_active } })
                    }
                    className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                      g.is_active
                        ? "bg-emerald-500/15 text-emerald-300"
                        : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {g.is_active ? "Active" : "Archived"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (isBeingEdited) resetForm();
                      deleteGame.mutate(g.id);
                    }}
                    className="rounded p-1.5 text-slate-400 hover:bg-rose-950 hover:text-rose-300"
                    title="Delete game"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}

function TeamsRostersTab() {
  const { data: games } = useAdminGames(true);
  const { data: users } = useAdminUsers(true);
  const teamGames = (games ?? []).filter((g) => g.teams_enabled);

  const [selectedGameId, setSelectedGameId] = useState<string>("");
  const activeGameId = selectedGameId || teamGames[0]?.id || "";
  const activeGame = teamGames.find((g) => g.id === activeGameId);
  const isWeighted = activeGame ? isWeightedTeamStrategy(activeGame.team_strategy) : false;

  const { data: teams } = useAdminTeams(activeGameId || undefined);
  const createTeam = useAdminCreateTeam();
  const deleteTeam = useAdminDeleteTeam();
  const assignMember = useAdminAssignMember();
  const updateWeight = useAdminUpdateMemberWeight();
  const removeMember = useAdminRemoveMember();

  const [newTeamName, setNewTeamName] = useState("");
  const [assignTeamId, setAssignTeamId] = useState<string>("");
  const [assignUserId, setAssignUserId] = useState<string>("");
  const [assignWeight, setAssignWeight] = useState("1.0");

  if (teamGames.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
        Create a team-enabled game first to configure teams and rosters.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <label className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Game:
        </label>
        <select
          value={activeGameId}
          onChange={(e) => setSelectedGameId(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
        >
          {teamGames.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!newTeamName.trim() || !activeGameId) return;
            createTeam.mutate(
              { gameId: activeGameId, name: newTeamName.trim() },
              { onSuccess: () => setNewTeamName("") }
            );
          }}
          className="ml-auto flex items-center gap-2"
        >
          <input
            value={newTeamName}
            onChange={(e) => setNewTeamName(e.target.value)}
            placeholder="New team name"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
          >
            <Plus className="h-4 w-4" />
            Add Team
          </button>
        </form>
      </div>

      {/* Assign Member Form */}
      {(teams?.length ?? 0) > 0 && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const targetTeam = assignTeamId || teams?.[0]?.id;
            const targetUser = assignUserId || users?.[0]?.id;
            if (!targetTeam || !targetUser || !activeGameId) return;
            assignMember.mutate({
              teamId: targetTeam,
              gameId: activeGameId,
              userId: targetUser,
              ...(isWeighted ? { weight: assignWeight } : {}),
            });
          }}
          className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4"
        >
          <div>
            <label className="mb-1 block text-xs text-slate-400">Player</label>
            <select
              value={assignUserId || users?.[0]?.id || ""}
              onChange={(e) => setAssignUserId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              {(users ?? []).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.display_name} (@{u.username})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Team</label>
            <select
              value={assignTeamId || teams?.[0]?.id || ""}
              onChange={(e) => setAssignTeamId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              {(teams ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </div>
          {isWeighted && (
            <div>
              <label className="mb-1 block text-xs text-slate-400">Weight (&gt; 0)</label>
              <input
                type="number"
                step="0.05"
                min="0.01"
                value={assignWeight}
                onChange={(e) => setAssignWeight(e.target.value)}
                className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white tabular-nums"
              />
            </div>
          )}
          <button
            type="submit"
            className="rounded-lg bg-emerald-600 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-emerald-500"
          >
            Assign / Move
          </button>
        </form>
      )}

      {/* Team Cards */}
      <div className="grid gap-4 md:grid-cols-2">
        {(teams ?? []).map((team) => (
          <div key={team.id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="font-semibold text-white">{team.name}</h3>
              <button
                type="button"
                onClick={() => deleteTeam.mutate({ teamId: team.id, gameId: activeGameId })}
                className="rounded p-1 text-slate-400 hover:bg-rose-950 hover:text-rose-300"
                title="Delete team"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
            {team.members.length === 0 ? (
              <p className="text-xs text-slate-500">No members yet.</p>
            ) : (
              <div className="divide-y divide-slate-800/70">
                {team.members.map((m) => (
                  <div key={m.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                    <div>
                      <div className="font-medium text-slate-200">{m.display_name}</div>
                      <div className="text-xs text-slate-500">@{m.username}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      {isWeighted && (
                        <input
                          type="number"
                          step="0.1"
                          min="0.01"
                          defaultValue={Number(m.weight)}
                          onBlur={(e) => {
                            const val = e.target.value.trim();
                            if (val && Number(val) > 0 && Number(val) !== Number(m.weight)) {
                              updateWeight.mutate({
                                memberId: m.id,
                                gameId: activeGameId,
                                weight: val,
                              });
                            }
                          }}
                          className="w-20 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-right text-xs text-white tabular-nums"
                        />
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          removeMember.mutate({ memberId: m.id, gameId: activeGameId })
                        }
                        className="rounded p-1 text-slate-400 hover:bg-rose-950 hover:text-rose-300"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function ModerationTab() {
  const { data: games } = useAdminGames(true);
  const [gameFilter, setGameFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<SubmissionStatus | "">("");

  const { data: submissions, isLoading } = useAdminSubmissions({
    gameId: gameFilter || undefined,
    status: statusFilter,
  });
  const updateSub = useAdminUpdateSubmission();
  const deleteSub = useAdminDeleteSubmission();

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <select
          value={gameFilter}
          onChange={(e) => setGameFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
        >
          <option value="">All Games</option>
          {(games ?? []).map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as SubmissionStatus | "")}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
        >
          <option value="">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      {isLoading ? (
        <p className="text-sm text-slate-400">Loading submissions…</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/60">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-900 text-xs uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3">Game</th>
                <th className="px-4 py-3">Player</th>
                <th className="px-4 py-3">Score</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Played At</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(submissions ?? []).map((s) => (
                <tr key={s.id}>
                  <td className="px-4 py-3 font-medium text-white">{s.game_name}</td>
                  <td className="px-4 py-3 text-slate-300">{s.display_name}</td>
                  <td className="px-4 py-3 font-semibold text-indigo-300 tabular-nums">
                    {formatScore(s.score, s.decimals, s.score_unit)}
                    {s.notes && (
                      <div className="text-xs font-normal text-slate-400">{s.notes}</div>
                    )}
                  </td>
                  <td className="px-4 py-3 capitalize text-slate-300">{s.status}</td>
                  <td className="px-4 py-3 text-xs text-slate-400">
                    {new Date(s.played_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="flex justify-end gap-1.5">
                      {s.status !== "approved" && (
                        <button
                          type="button"
                          onClick={() =>
                            updateSub.mutate({ id: s.id, payload: { status: "approved" } })
                          }
                          title="Approve"
                          className="rounded p-1.5 text-emerald-400 hover:bg-emerald-950"
                        >
                          <Check className="h-4 w-4" />
                        </button>
                      )}
                      {s.status !== "rejected" && (
                        <button
                          type="button"
                          onClick={() =>
                            updateSub.mutate({ id: s.id, payload: { status: "rejected" } })
                          }
                          title="Reject"
                          className="rounded p-1.5 text-amber-400 hover:bg-amber-950"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => deleteSub.mutate(s.id)}
                        title="Delete"
                        className="rounded p-1.5 text-slate-400 hover:bg-rose-950 hover:text-rose-300"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
