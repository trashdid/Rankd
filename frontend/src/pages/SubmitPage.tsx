import { Clock, Edit3, Trash2 } from "lucide-react";
import { useState } from "react";
import { ApiError } from "../api/client";
import {
  useAuthMe,
  useDeleteSubmission,
  useGames,
  useMySubmissions,
  useUpdateSubmission,
} from "../api/hooks";
import { SubmitScoreForm } from "../components/SubmitScoreModal";
import type { Submission } from "../types/api";
import { formatScore } from "../utils/rules";

function StatusBadge({ status }: { status: Submission["status"] }) {
  const styles: Record<Submission["status"], string> = {
    approved: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
    pending: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
    rejected: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
  };
  return (
    <span
      className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium capitalize ring-1 ${styles[status]}`}
    >
      {status}
    </span>
  );
}

export function SubmitPage() {
  const { data: auth, isLoading: authLoading } = useAuthMe();
  const isAuthenticated = Boolean(auth?.user);
  const { data: games } = useGames(isAuthenticated);
  const { data: submissions, isLoading } = useMySubmissions(undefined, isAuthenticated);
  const updateSub = useUpdateSubmission();
  const deleteSub = useDeleteSubmission();

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editScore, setEditScore] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [rowError, setRowError] = useState<string | null>(null);

  if (authLoading) {
    return <div className="py-16 text-center text-sm text-slate-400">Loading…</div>;
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-slate-800 bg-slate-900/60 p-8 text-center">
        <h1 className="text-xl font-bold text-white">Sign in to Submit Scores</h1>
        <p className="mt-2 text-sm text-slate-400">
          Authenticate to record scores and manage your recent submissions.
        </p>
        <a
          href="/api/auth/login"
          className="mt-5 inline-flex rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500"
        >
          Sign in with Authentik
        </a>
      </div>
    );
  }

  const startEdit = (s: Submission) => {
    setEditingId(s.id);
    setEditScore(String(Number(s.score)));
    setEditNotes(s.notes ?? "");
    setRowError(null);
  };

  const saveEdit = async (id: string) => {
    setRowError(null);
    try {
      await updateSub.mutateAsync({
        id,
        payload: { score: editScore, notes: editNotes },
      });
      setEditingId(null);
    } catch (err) {
      setRowError(err instanceof ApiError ? err.detail : "Failed to update submission.");
    }
  };

  return (
    <div className="space-y-8">
      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h1 className="mb-4 text-xl font-bold text-white">Submit a Score</h1>
        <SubmitScoreForm games={games ?? []} />
      </section>

      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">My Submissions</h2>
          {rowError && <span className="text-xs text-rose-400">{rowError}</span>}
        </div>

        {isLoading ? (
          <p className="text-sm text-slate-400">Loading your submissions…</p>
        ) : !submissions || submissions.length === 0 ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-center text-sm text-slate-400">
            You haven&apos;t submitted any scores yet.
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/60">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 bg-slate-900 text-xs uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-4 py-3">Game</th>
                  <th className="px-4 py-3">Score</th>
                  <th className="px-4 py-3">Team Snapshot</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Played At</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {submissions.map((s) => {
                  const isEditing = editingId === s.id;
                  return (
                    <tr key={s.id}>
                      <td className="px-4 py-3 font-medium text-white">{s.game_name}</td>
                      <td className="px-4 py-3 tabular-nums">
                        {isEditing ? (
                          <div className="flex flex-col gap-1.5">
                            <input
                              type="number"
                              step="any"
                              value={editScore}
                              onChange={(e) => setEditScore(e.target.value)}
                              className="w-28 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
                            />
                            <input
                              type="text"
                              value={editNotes}
                              onChange={(e) => setEditNotes(e.target.value)}
                              placeholder="Notes"
                              className="w-40 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
                            />
                          </div>
                        ) : (
                          <div>
                            <div className="font-semibold text-indigo-300">
                              {formatScore(s.score, s.decimals, s.score_unit)}
                            </div>
                            {s.notes && <div className="text-xs text-slate-400">{s.notes}</div>}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-300">
                        {s.team_name ?? <span className="text-slate-500">—</span>}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={s.status} />
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-400">
                        <div>{new Date(s.played_at).toLocaleString()}</div>
                        {s.can_edit && s.edit_window_expires_at && (
                          <div className="mt-0.5 inline-flex items-center gap-1 text-[11px] text-emerald-400">
                            <Clock className="h-3 w-3" />
                            Editable until {new Date(s.edit_window_expires_at).toLocaleTimeString()}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {isEditing ? (
                          <div className="flex justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => void saveEdit(s.id)}
                              className="rounded bg-indigo-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-indigo-500"
                            >
                              Save
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingId(null)}
                              className="rounded bg-slate-800 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-700"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : s.can_edit ? (
                          <div className="flex justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => startEdit(s)}
                              title="Edit submission"
                              className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                            >
                              <Edit3 className="h-4 w-4" />
                            </button>
                            <button
                              type="button"
                              onClick={() => deleteSub.mutate(s.id)}
                              title="Delete submission"
                              className="rounded p-1.5 text-slate-400 hover:bg-rose-950 hover:text-rose-300"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </div>
                        ) : (
                          <span className="text-xs text-slate-500">Locked</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
