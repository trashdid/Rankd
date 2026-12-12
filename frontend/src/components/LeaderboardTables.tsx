import { ChevronDown, ChevronRight, Medal, Users } from "lucide-react";
import { Fragment, useState } from "react";
import type { Game, IndividualEntry, TeamEntry } from "../types/api";
import { formatScore, isWeightedTeamStrategy } from "../utils/rules";

function RankBadge({ rank }: { rank: number | null }) {
  if (rank === null) {
    return (
      <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-slate-800 text-xs font-medium text-slate-400">
        —
      </span>
    );
  }
  if (rank === 1) {
    return (
      <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-amber-400/20 text-xs font-bold text-amber-300 ring-1 ring-amber-400/40">
        <Medal className="h-3.5 w-3.5" />
      </span>
    );
  }
  if (rank === 2) {
    return (
      <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-slate-300/15 text-xs font-bold text-slate-200 ring-1 ring-slate-300/30">
        2
      </span>
    );
  }
  if (rank === 3) {
    return (
      <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-orange-500/20 text-xs font-bold text-orange-300 ring-1 ring-orange-500/40">
        3
      </span>
    );
  }
  return (
    <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-slate-800/80 text-xs font-semibold text-slate-300 tabular-nums">
      {rank}
    </span>
  );
}

export function IndividualLeaderboardTable({
  game,
  entries,
}: {
  game: Game;
  entries: IndividualEntry[];
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const { decimals, score_unit } = game.config;

  if (entries.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
        No qualifying individual scores for this timeframe yet.
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-800 bg-slate-900 text-xs uppercase tracking-wider text-slate-400">
          <tr>
            <th className="w-14 px-4 py-3">Rank</th>
            <th className="px-4 py-3">Player</th>
            {game.teams_enabled && <th className="hidden px-4 py-3 sm:table-cell">Team</th>}
            <th className="px-4 py-3 text-right">Games</th>
            <th className="px-4 py-3 text-right">Score</th>
            <th className="w-10 px-2 py-3" />
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {entries.map((entry) => {
            const isOpen = expandedId === entry.user_id;
            const colSpan = game.teams_enabled ? 6 : 5;
            return (
              <Fragment key={entry.user_id}>
                <tr
                  onClick={() => setExpandedId(isOpen ? null : entry.user_id)}
                  className="cursor-pointer transition hover:bg-slate-800/50"
                >
                  <td className="px-4 py-3">
                    <RankBadge rank={entry.rank} />
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-white">{entry.display_name}</div>
                    <div className="text-xs text-slate-400">@{entry.username}</div>
                  </td>
                  {game.teams_enabled && (
                    <td className="hidden px-4 py-3 text-slate-300 sm:table-cell">
                      {entry.team_name ? (
                        <span className="rounded-md bg-slate-800 px-2 py-0.5 text-xs font-medium text-slate-200">
                          {entry.team_name}
                        </span>
                      ) : (
                        <span className="text-xs text-slate-500">Unassigned</span>
                      )}
                    </td>
                  )}
                  <td className="px-4 py-3 text-right text-slate-300 tabular-nums">
                    {entry.submission_count}
                  </td>
                  <td className="px-4 py-3 text-right font-semibold text-indigo-300 tabular-nums">
                    {formatScore(entry.score, decimals, score_unit)}
                  </td>
                  <td className="px-2 py-3 text-slate-400">
                    {isOpen ? (
                      <ChevronDown className="h-4 w-4" />
                    ) : (
                      <ChevronRight className="h-4 w-4" />
                    )}
                  </td>
                </tr>
                {isOpen && (
                  <tr className="bg-slate-950/60">
                    <td colSpan={colSpan} className="px-4 py-3">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-medium uppercase tracking-wider text-slate-400">
                        <span>Contributing Submissions ({entry.submission_count})</span>
                        {entry.submissions.length < entry.submission_count && (
                          <span className="font-normal normal-case text-slate-400">
                            Showing latest {entry.submissions.length} of {entry.submission_count}{" "}
                            submissions
                          </span>
                        )}
                      </div>
                      <div className="mt-2 divide-y divide-slate-800/60 rounded-lg border border-slate-800 bg-slate-900/60">
                        {entry.submissions.map((sub) => (
                          <div
                            key={sub.submission_id}
                            className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                          >
                            <div className="flex items-center gap-3">
                              <span className="font-semibold text-white tabular-nums">
                                {formatScore(sub.score, decimals, score_unit)}
                              </span>
                              {sub.notes && <span className="text-slate-300">{sub.notes}</span>}
                            </div>
                            <span className="text-slate-400">
                              {new Date(sub.played_at).toLocaleString()}
                            </span>
                          </div>
                        ))}
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function TeamLeaderboardTable({
  game,
  teams,
  unrankedTeams,
}: {
  game: Game;
  teams: TeamEntry[];
  unrankedTeams: TeamEntry[];
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const { decimals, score_unit } = game.config;
  const showWeights = isWeightedTeamStrategy(game.team_strategy);

  if (teams.length === 0 && unrankedTeams.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
        No teams configured for this game yet. Admins can create teams in the Admin panel.
      </div>
    );
  }

  const renderTeamRow = (team: TeamEntry, isUnranked: boolean) => {
    const isOpen = expandedId === team.team_id;
    return (
      <Fragment key={team.team_id}>
        <tr
          onClick={() => setExpandedId(isOpen ? null : team.team_id)}
          className={`cursor-pointer transition hover:bg-slate-800/50 ${
            isUnranked ? "opacity-70" : ""
          }`}
        >
          <td className="px-4 py-3">
            <RankBadge rank={team.rank} />
          </td>
          <td className="px-4 py-3">
            <div className="flex items-center gap-2 font-medium text-white">
              <Users className="h-4 w-4 text-indigo-400" />
              <span>{team.team_name}</span>
            </div>
            <div className="text-xs text-slate-400">
              {team.active_member_count}/{team.total_member_count} active members
            </div>
          </td>
          <td className="px-4 py-3 text-right text-slate-300 tabular-nums">
            {team.submission_count}
          </td>
          <td className="px-4 py-3 text-right font-semibold text-emerald-300 tabular-nums">
            {formatScore(team.score, decimals, score_unit)}
          </td>
          <td className="px-2 py-3 text-slate-400">
            {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
          </td>
        </tr>
        {isOpen && (
          <tr className="bg-slate-950/60">
            <td colSpan={5} className="px-4 py-3">
              <div className="mb-2 flex items-center justify-between text-xs text-slate-400">
                <span className="font-medium uppercase tracking-wider">
                  Math Breakdown ({game.team_strategy.replace(/_/g, " ")})
                </span>
                <span>
                  {game.config.exclude_inactive_members
                    ? "Inactive members excluded"
                    : "Inactive members included"}
                </span>
              </div>
              {team.members.length === 0 ? (
                <p className="text-xs text-slate-500">No members assigned to this team.</p>
              ) : (
                <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-900/60">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="px-3 py-2">Member</th>
                        <th className="px-3 py-2 text-right">Games</th>
                        <th className="px-3 py-2 text-right">Ind. Score</th>
                        {showWeights && <th className="px-3 py-2 text-right">Weight</th>}
                        <th className="px-3 py-2 text-right">Share</th>
                        <th className="px-3 py-2 text-right">Contribution</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {team.members.map((m) => (
                        <tr
                          key={m.user_id}
                          className={m.is_active ? "text-slate-200" : "text-slate-500"}
                        >
                          <td className="px-3 py-2 font-medium">
                            {m.display_name}
                            {!m.is_active && (
                              <span className="ml-1.5 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                                inactive
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums">{m.submission_count}</td>
                          <td className="px-3 py-2 text-right tabular-nums">
                            {formatScore(m.individual_score, decimals, score_unit)}
                          </td>
                          {showWeights && (
                            <td className="px-3 py-2 text-right tabular-nums">
                              {Number(m.weight).toFixed(2)}×
                            </td>
                          )}
                          <td className="px-3 py-2 text-right tabular-nums">
                            {(Number(m.effective_weight_share) * 100).toFixed(1)}%
                          </td>
                          <td className="px-3 py-2 text-right font-medium text-emerald-300 tabular-nums">
                            {formatScore(m.weighted_contribution, decimals, score_unit)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  return (
    <div className="space-y-4">
      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-800 bg-slate-900 text-xs uppercase tracking-wider text-slate-400">
            <tr>
              <th className="w-14 px-4 py-3">Rank</th>
              <th className="px-4 py-3">Team</th>
              <th className="px-4 py-3 text-right">Games</th>
              <th className="px-4 py-3 text-right">Score</th>
              <th className="w-10 px-2 py-3" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {teams.map((t) => renderTeamRow(t, false))}
            {unrankedTeams.map((t) => renderTeamRow(t, true))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
