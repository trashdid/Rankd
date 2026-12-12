import { PlusCircle, Sparkles, TrendingUp, Trophy, Users } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useAuthMe, useEloLeaderboard, useGames, useLeaderboard } from "../api/hooks";
import { IndividualEloTable, TeamEloTable } from "../components/EloTables";
import {
  IndividualLeaderboardTable,
  TeamLeaderboardTable,
} from "../components/LeaderboardTables";
import { SubmitScoreModal } from "../components/SubmitScoreModal";
import type { Timeframe } from "../types/api";
import { formatRulesSummary } from "../utils/rules";

const TIMEFRAMES: { key: Timeframe; label: string }[] = [
  { key: "day", label: "Today" },
  { key: "week", label: "This Week" },
  { key: "month", label: "This Month" },
  { key: "all", label: "All-Time" },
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
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-500/20 text-indigo-400 ring-1 ring-indigo-500/30">
          <Sparkles className="h-7 w-7" />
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

  return (
    <div className="space-y-6">
      {/* Header Controls */}
      <div className="flex flex-col gap-4 rounded-2xl border border-slate-800 bg-slate-900/60 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-2">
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

        <div className="flex flex-wrap items-center gap-3">
          {eloEnabled && (
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-1">
              <button
                type="button"
                onClick={() => setViewMode("scores")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition ${
                  effectiveViewMode === "scores"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Trophy className="h-3.5 w-3.5" />
                Scores
              </button>
              <button
                type="button"
                onClick={() => setViewMode("elo")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition ${
                  effectiveViewMode === "elo"
                    ? "bg-emerald-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <TrendingUp className="h-3.5 w-3.5" />
                Elo Ratings
              </button>
            </div>
          )}

          {effectiveViewMode === "scores" && (
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-1">
              {TIMEFRAMES.map((tf) => (
                <button
                  key={tf.key}
                  type="button"
                  onClick={() => setTimeframe(tf.key)}
                  className={`rounded-md px-3 py-1 text-xs font-medium transition ${
                    timeframe === tf.key
                      ? "bg-indigo-600 text-white"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  {tf.label}
                </button>
              ))}
            </div>
          )}

          {auth?.user && activeGame && (
            <button
              type="button"
              onClick={() => setSubmitOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
            >
              <PlusCircle className="h-4 w-4" />
              Submit Score
            </button>
          )}
        </div>
      </div>

      {/* View Switcher (when teams enabled) */}
      {activeGame?.teams_enabled && (
        <div className="flex items-center gap-2 lg:hidden">
          <button
            type="button"
            onClick={() => setActiveTab("teams")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium ${
              effectiveTab === "teams"
                ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40"
                : "bg-slate-900 text-slate-400"
            }`}
          >
            <Users className="h-4 w-4" />
            Team Rankings
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("individuals")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium ${
              effectiveTab === "individuals"
                ? "bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-500/40"
                : "bg-slate-900 text-slate-400"
            }`}
          >
            <Trophy className="h-4 w-4" />
            Individual Rankings
          </button>
        </div>
      )}

      {/* Leaderboards */}
      {effectiveViewMode === "elo" ? (
        eloLoading || !eloLeaderboard ? (
          <div className="py-12 text-center text-sm text-slate-400">Calculating Elo ratings…</div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800/80 bg-slate-900/40 px-4 py-2.5 text-xs text-slate-400">
              <span>
                Daily multiplayer Elo (includes today&apos;s in-progress scores) · Start{" "}
                <strong className="text-slate-200">{eloLeaderboard.initial_rating}</strong> ·{" "}
                <strong className="text-slate-200">K={eloLeaderboard.k_factor}</strong>
              </span>
              <span className="tabular-nums">
                {eloLeaderboard.total_rated_individual_days} rated individual day
                {eloLeaderboard.total_rated_individual_days === 1 ? "" : "s"}
                {eloLeaderboard.game.teams_enabled
                  ? ` · ${eloLeaderboard.total_rated_team_days} rated team day${
                      eloLeaderboard.total_rated_team_days === 1 ? "" : "s"
                    }`
                  : ""}
              </span>
            </div>

            {eloLeaderboard.game.teams_enabled ? (
              <div className="grid gap-6 lg:grid-cols-2">
                <section className={effectiveTab === "teams" ? "block" : "hidden lg:block"}>
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                      <Users className="h-4 w-4 text-emerald-400" />
                      Team Elo Rankings
                    </h2>
                    <span className="text-xs text-slate-400">Click any team for rating history</span>
                  </div>
                  <TeamEloTable
                    game={eloLeaderboard.game}
                    teams={eloLeaderboard.teams}
                    unrankedTeams={eloLeaderboard.unranked_teams}
                  />
                </section>

                <section className={effectiveTab === "individuals" ? "block" : "hidden lg:block"}>
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                      <TrendingUp className="h-4 w-4 text-indigo-400" />
                      Individual Elo Rankings
                    </h2>
                    <span className="text-xs text-slate-400">
                      Click any player for rating history
                    </span>
                  </div>
                  <IndividualEloTable
                    game={eloLeaderboard.game}
                    entries={eloLeaderboard.individuals}
                  />
                </section>
              </div>
            ) : (
              <section>
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                    <TrendingUp className="h-4 w-4 text-indigo-400" />
                    Individual Elo Rankings
                  </h2>
                  <span className="text-xs text-slate-400">Click any player for rating history</span>
                </div>
                <IndividualEloTable
                  game={eloLeaderboard.game}
                  entries={eloLeaderboard.individuals}
                />
              </section>
            )}
          </div>
        )
      ) : lbLoading || !leaderboard ? (
        <div className="py-12 text-center text-sm text-slate-400">Calculating standings…</div>
      ) : leaderboard.game.teams_enabled ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <section className={effectiveTab === "teams" ? "block" : "hidden lg:block"}>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Users className="h-4 w-4 text-emerald-400" />
                Team Rankings
              </h2>
              <span className="text-xs text-slate-400">Click any team for math breakdown</span>
            </div>
            <TeamLeaderboardTable
              game={leaderboard.game}
              teams={leaderboard.teams}
              unrankedTeams={leaderboard.unranked_teams}
            />
          </section>

          <section className={effectiveTab === "individuals" ? "block" : "hidden lg:block"}>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Trophy className="h-4 w-4 text-indigo-400" />
                Individual Rankings
              </h2>
              <span className="text-xs text-slate-400">Click any player for submissions</span>
            </div>
            <IndividualLeaderboardTable
              game={leaderboard.game}
              entries={leaderboard.individuals}
            />
          </section>
        </div>
      ) : (
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Trophy className="h-4 w-4 text-indigo-400" />
              Individual Rankings
            </h2>
            <span className="text-xs text-slate-400">Click any player for submissions</span>
          </div>
          <IndividualLeaderboardTable
            game={leaderboard.game}
            entries={leaderboard.individuals}
          />
        </section>
      )}

      <SubmitScoreModal
        open={submitOpen}
        onClose={() => setSubmitOpen(false)}
        games={games}
        initialGameId={activeGame?.id}
      />
    </div>
  );
}
