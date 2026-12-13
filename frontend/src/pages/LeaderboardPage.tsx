import { PlusCircle, TrendingUp, Trophy, Users } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useAuthMe, useEloLeaderboard, useGames, useLeaderboard } from "../api/hooks";
import { IndividualEloTable, TeamEloTable } from "../components/EloTables";
import {
  IndividualLeaderboardTable,
  TeamLeaderboardTable,
} from "../components/LeaderboardTables";
import { RankdLogo } from "../components/RankdLogo";
import { SlidingTabs } from "../components/SlidingTabs";
import { SubmitScoreModal } from "../components/SubmitScoreModal";
import type { Timeframe } from "../types/api";
import { formatRulesSummary } from "../utils/rules";

const TIMEFRAMES: readonly { value: Timeframe; label: string }[] = [
  { value: "day", label: "Today" },
  { value: "week", label: "This Week" },
  { value: "month", label: "This Month" },
  { value: "all", label: "All-Time" },
];

export function LeaderboardPage() {
  const { slug } = useParams<{ slug?: string }>();
  const navigate = useNavigate();
  const { data: auth } = useAuthMe();
  const { data: games, isLoading: gamesLoading } = useGames(true);

  const [timeframe, setTimeframe] = useState<Timeframe>("day");
  const [viewMode, setViewMode] = useState<"scores" | "elo">("scores");
  const [activeTab, setActiveTab] = useState<"teams" | "individuals">("teams");
  const [submitOpen, setSubmitOpen] = useState(false);

  const activeGame =
    games?.find((g) => g.slug === slug) ?? (games && games.length > 0 ? games[0] : undefined);

  const eloEnabled = Boolean(activeGame?.config.elo_enabled);
  const effectiveViewMode = eloEnabled ? viewMode : "scores";

  const { data: leaderboard, isLoading: lbLoading } = useLeaderboard(
    activeGame?.slug,
    timeframe,
    effectiveViewMode === "scores"
  );
  const { data: eloLeaderboard, isLoading: eloLoading } = useEloLeaderboard(
    activeGame?.slug,
    eloEnabled && effectiveViewMode === "elo"
  );

  if (gamesLoading) {
    return <div className="py-16 text-center text-sm text-slate-400">Loading leaderboards…</div>;
  }

  // First-Run Onboarding State when 0 games exist
  if (!games || games.length === 0) {
    return (
      <div className="mx-auto max-w-2xl rounded-2xl border border-slate-800 bg-slate-900/60 p-10 text-center">
        <div className="mx-auto mb-4 flex justify-center">
          <RankdLogo className="h-14 w-14 drop-shadow-md" />
        </div>
        <h1 className="text-2xl font-bold text-white">Welcome to Rankd</h1>
        <p className="mt-2 text-sm text-slate-400">
          No games have been configured yet. Create your first leaderboard from a curated template
          or build a custom ruleset with individual and team scoring.
        </p>
        <div className="mt-6 flex justify-center gap-3">
          {auth?.user?.is_admin ? (
            <Link
              to="/admin"
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
            >
              <PlusCircle className="h-4 w-4" />
              Create Your First Game
            </Link>
          ) : auth?.user ? (
            <span className="rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-xs text-slate-400">
              Ask an administrator to configure the first game.
            </span>
          ) : (
            <a
              href="/api/auth/login"
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500"
            >
              Sign in as Admin to Get Started
            </a>
          )}
        </div>
      </div>
    );
  }

  const effectiveTab = activeGame?.teams_enabled ? activeTab : "individuals";

  const teamCount =
    effectiveViewMode === "elo"
      ? eloLeaderboard
        ? eloLeaderboard.teams.length + eloLeaderboard.unranked_teams.length
        : undefined
      : leaderboard
        ? leaderboard.teams.length + leaderboard.unranked_teams.length
        : undefined;

  const individualCount =
    effectiveViewMode === "elo"
      ? eloLeaderboard?.individuals.length
      : leaderboard?.individuals.length;

  return (
    <div className="space-y-6">
      {/* Header Controls (invariant across Scores / Elo so switching never shifts the header) */}
      <div className="flex flex-col gap-4 rounded-2xl border border-slate-800 bg-slate-900/60 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="Select game"
              value={activeGame?.slug ?? ""}
              onChange={(e) => navigate(`/games/${e.target.value}`)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-lg font-bold text-white focus:border-indigo-500 focus:outline-none"
            >
              {games.map((g) => (
                <option key={g.id} value={g.slug}>
                  {g.name}
                </option>
              ))}
            </select>
            {activeGame && (
              <span className="inline-flex items-center rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs font-medium text-indigo-300">
                {formatRulesSummary(activeGame)}
              </span>
            )}
          </div>
          {activeGame?.description && (
            <p className="text-sm text-slate-400">{activeGame.description}</p>
          )}
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-3">
          {eloEnabled && (
            <SlidingTabs
              ariaLabel="Leaderboard view mode"
              value={effectiveViewMode}
              onChange={setViewMode}
              options={[
                {
                  value: "scores",
                  label: "Scores",
                  icon: <Trophy className="h-3.5 w-3.5" />,
                  accent: "indigo",
                },
                {
                  value: "elo",
                  label: "Elo Ratings",
                  icon: <TrendingUp className="h-3.5 w-3.5" />,
                  accent: "emerald",
                },
              ]}
            />
          )}

          {auth?.user && activeGame && (
            <button
              type="button"
              onClick={() => setSubmitOpen(true)}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
            >
              <PlusCircle className="h-4 w-4" />
              Submit Score
            </button>
          )}
        </div>
      </div>

      {/* Category Switcher / Section Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        {activeGame?.teams_enabled ? (
          <SlidingTabs
            ariaLabel="Leaderboard category"
            size="md"
            value={effectiveTab}
            onChange={setActiveTab}
            options={[
              {
                value: "teams",
                label: "Teams",
                icon: <Users className="h-4 w-4" />,
                badge: teamCount,
                accent: "emerald",
              },
              {
                value: "individuals",
                label: "Individuals",
                icon:
                  effectiveViewMode === "elo" ? (
                    <TrendingUp className="h-4 w-4" />
                  ) : (
                    <Trophy className="h-4 w-4" />
                  ),
                badge: individualCount,
                accent: "indigo",
              },
            ]}
          />
        ) : (
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            {effectiveViewMode === "elo" ? (
              <TrendingUp className="h-4 w-4 text-emerald-400" />
            ) : (
              <Trophy className="h-4 w-4 text-indigo-400" />
            )}
            <span>{effectiveViewMode === "elo" ? "Individual Elo" : "Individual Rankings"}</span>
          </h2>
        )}
        <span className="text-xs text-slate-400">
          {effectiveViewMode === "elo"
            ? effectiveTab === "teams"
              ? "Click any team for rating history"
              : "Click any player for rating history"
            : effectiveTab === "teams"
              ? "Click any team for math breakdown"
              : "Click any player for submissions"}
        </span>
      </div>

      {/* Mode Context Bar + Leaderboards */}
      <div className="space-y-4">
        <div className="flex min-h-[52px] flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800/80 bg-slate-900/40 px-4 py-2 text-xs text-slate-400">
          {effectiveViewMode === "elo" ? (
            <>
              <span>
                Daily multiplayer Elo (includes today&apos;s in-progress scores) · Start{" "}
                <strong className="text-slate-200">
                  {eloLeaderboard?.initial_rating ?? activeGame?.config.elo_initial_rating}
                </strong>{" "}
                ·{" "}
                <strong className="text-slate-200">
                  K={eloLeaderboard?.k_factor ?? activeGame?.config.elo_k_factor}
                </strong>
              </span>
              {eloLeaderboard && (
                <span className="tabular-nums">
                  {eloLeaderboard.total_rated_individual_days} rated individual day
                  {eloLeaderboard.total_rated_individual_days === 1 ? "" : "s"}
                  {eloLeaderboard.game.teams_enabled
                    ? ` · ${eloLeaderboard.total_rated_team_days} rated team day${
                        eloLeaderboard.total_rated_team_days === 1 ? "" : "s"
                      }`
                    : ""}
                </span>
              )}
            </>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-medium text-slate-300">Timeframe</span>
                <SlidingTabs
                  ariaLabel="Leaderboard timeframe"
                  value={timeframe}
                  onChange={setTimeframe}
                  options={TIMEFRAMES}
                />
              </div>
              <span className="hidden text-xs text-slate-400 sm:inline">
                Showing{" "}
                <strong className="text-slate-200">
                  {TIMEFRAMES.find((tf) => tf.value === timeframe)?.label}
                </strong>{" "}
                standings
              </span>
            </>
          )}
        </div>

        {effectiveViewMode === "elo" ? (
          eloLoading || !eloLeaderboard ? (
            <div className="py-12 text-center text-sm text-slate-400">Calculating Elo ratings…</div>
          ) : eloLeaderboard.game.teams_enabled && effectiveTab === "teams" ? (
            <section>
              <TeamEloTable
                game={eloLeaderboard.game}
                teams={eloLeaderboard.teams}
                unrankedTeams={eloLeaderboard.unranked_teams}
              />
            </section>
          ) : (
            <section>
              <IndividualEloTable
                game={eloLeaderboard.game}
                entries={eloLeaderboard.individuals}
              />
            </section>
          )
        ) : lbLoading || !leaderboard ? (
          <div className="py-12 text-center text-sm text-slate-400">Calculating standings…</div>
        ) : leaderboard.game.teams_enabled && effectiveTab === "teams" ? (
          <section>
            <TeamLeaderboardTable
              game={leaderboard.game}
              teams={leaderboard.teams}
              unrankedTeams={leaderboard.unranked_teams}
            />
          </section>
        ) : (
          <section>
            <IndividualLeaderboardTable
              game={leaderboard.game}
              entries={leaderboard.individuals}
            />
          </section>
        )}
      </div>

      <SubmitScoreModal
        open={submitOpen}
        onClose={() => setSubmitOpen(false)}
        games={games}
        initialGameId={activeGame?.id}
      />
    </div>
  );
}
