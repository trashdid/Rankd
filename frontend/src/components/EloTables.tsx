import { ChevronDown, ChevronRight, Medal, Users } from "lucide-react";
import { Fragment, useState } from "react";
import type { EloDayEvent, EloIndividualEntry, EloTeamEntry, Game } from "../types/api";
import { formatScore } from "../utils/rules";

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

function DeltaBadge({ delta }: { delta: string }) {
  const num = Number(delta);
  if (!Number.isFinite(num) || num === 0) {
    return <span className="text-xs font-medium text-slate-400 tabular-nums">0</span>;
  }
  if (num > 0) {
    return (
      <span className="inline-flex items-center rounded-md bg-emerald-500/15 px-1.5 py-0.5 text-xs font-semibold text-emerald-300 tabular-nums">
        +{Math.round(num)}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-md bg-rose-500/15 px-1.5 py-0.5 text-xs font-semibold text-rose-300 tabular-nums">
      {Math.round(num)}
    </span>
  );
}

function HistoryBreakdown({
  history,
  decimals,
  scoreUnit,
  peakRating,
  dailyWins,
}: {
  history: EloDayEvent[];
  decimals: number;
  scoreUnit: string;
  peakRating: string;
  dailyWins: number;
}) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
        <span className="font-medium uppercase tracking-wider">
          Recent Rated Days ({history.length})
        </span>
        <div className="flex items-center gap-3 tabular-nums">
          <span>
            Peak Elo: <strong className="text-slate-200">{Math.round(Number(peakRating))}</strong>
          </span>
          <span>
            #1 Finishes: <strong className="text-amber-300">{dailyWins}</strong>
          </span>
        </div>
      </div>
      {history.length === 0 ? (
        <p className="text-xs text-slate-500">
          No rated days yet (at least 2 participants must submit on the same day).
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-900/60">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2 text-right">Daily Score</th>
                <th className="px-3 py-2 text-right">Place</th>
                <th className="px-3 py-2 text-right">Change</th>
                <th className="px-3 py-2 text-right">Elo After</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {history.map((ev) => (
                <tr key={ev.day} className="text-slate-200">
                  <td className="px-3 py-2 font-medium tabular-nums">{ev.day}</td>
                  <td className="px-3 py-2 text-right tabular-nums">
                    {formatScore(ev.daily_score, decimals, scoreUnit)}
                  </td>
                  <td className="px-3 py-2 text-right text-slate-300 tabular-nums">
                    #{ev.daily_rank} / {ev.participant_count}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <DeltaBadge delta={ev.delta} />
                  </td>
                  <td className="px-3 py-2 text-right font-semibold text-white tabular-nums">
                    {Math.round(Number(ev.rating_after))}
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

export function IndividualEloTable({
  game,
  entries,
}: {
  game: Game;
  entries: EloIndividualEntry[];
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const { decimals, score_unit } = game.config;

  if (entries.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
        No rated individual days yet. Elo begins once at least 2 players submit scores on the same
        day.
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
            <th className="px-4 py-3 text-right">Days</th>
            <th className="px-4 py-3 text-right">Last Δ</th>
            <th className="px-4 py-3 text-right">Elo</th>
            <th className="w-10 px-2 py-3" />
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {entries.map((entry) => {
            const isOpen = expandedId === entry.user_id;
            const colSpan = game.teams_enabled ? 7 : 6;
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
                    {entry.rated_days}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <DeltaBadge delta={entry.delta} />
                  </td>
                  <td className="px-4 py-3 text-right font-semibold text-indigo-300 tabular-nums">
                    {Math.round(Number(entry.rating))}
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
                      <HistoryBreakdown
                        history={entry.history}
                        decimals={decimals}
                        scoreUnit={score_unit}
                        peakRating={entry.peak_rating}
                        dailyWins={entry.daily_wins}
                      />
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

export function TeamEloTable({
  game,
  teams,
  unrankedTeams,
}: {
  game: Game;
  teams: EloTeamEntry[];
  unrankedTeams: EloTeamEntry[];
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const { decimals, score_unit } = game.config;

  if (teams.length === 0 && unrankedTeams.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
        No teams configured for this game yet. Admins can create teams in the Admin panel.
      </div>
    );
  }

  const renderRow = (team: EloTeamEntry, isUnranked: boolean) => {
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
              <Users className="h-4 w-4 text-emerald-400" />
              <span>{team.team_name}</span>
            </div>
            <div className="text-xs text-slate-400">
              {isUnranked ? "Unrated" : `${team.daily_wins} daily #1 finish${team.daily_wins === 1 ? "" : "es"}`}
            </div>
          </td>
          <td className="px-4 py-3 text-right text-slate-300 tabular-nums">{team.rated_days}</td>
          <td className="px-4 py-3 text-right">
            {isUnranked ? (
              <span className="text-xs text-slate-500">—</span>
            ) : (
              <DeltaBadge delta={team.delta} />
            )}
          </td>
          <td className="px-4 py-3 text-right font-semibold text-emerald-300 tabular-nums">
            {Math.round(Number(team.rating))}
          </td>
          <td className="px-2 py-3 text-slate-400">
            {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
          </td>
        </tr>
        {isOpen && (
          <tr className="bg-slate-950/60">
            <td colSpan={6} className="px-4 py-3">
              <HistoryBreakdown
                history={team.history}
                decimals={decimals}
                scoreUnit={score_unit}
                peakRating={team.peak_rating}
                dailyWins={team.daily_wins}
              />
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  return (
    <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-800 bg-slate-900 text-xs uppercase tracking-wider text-slate-400">
          <tr>
            <th className="w-14 px-4 py-3">Rank</th>
            <th className="px-4 py-3">Team</th>
            <th className="px-4 py-3 text-right">Days</th>
            <th className="px-4 py-3 text-right">Last Δ</th>
            <th className="px-4 py-3 text-right">Elo</th>
            <th className="w-10 px-2 py-3" />
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {teams.map((t) => renderRow(t, false))}
          {unrankedTeams.map((t) => renderRow(t, true))}
        </tbody>
      </table>
    </div>
  );
}
