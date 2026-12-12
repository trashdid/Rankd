import { X } from "lucide-react";
import { useState } from "react";
import { ApiError } from "../api/client";
import { useCreateSubmission } from "../api/hooks";
import type { Game } from "../types/api";

function toLocalDateTimeInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

export function SubmitScoreForm({
  games,
  initialGameId,
  onSuccess,
}: {
  games: Game[];
  initialGameId?: string;
  onSuccess?: () => void;
}) {
  const [gameId, setGameId] = useState(initialGameId ?? games[0]?.id ?? "");
  const selectedGame = games.find((g) => g.id === gameId) ?? games[0];

  const [score, setScore] = useState("");
  const [notes, setNotes] = useState("");
  const [playedAt, setPlayedAt] = useState(() => toLocalDateTimeInput(new Date()));
  const [extraData, setExtraData] = useState<Record<string, string>>({});
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const createMutation = useCreateSubmission();

  if (!selectedGame) {
    return <p className="text-sm text-slate-400">No active games available to submit scores to.</p>;
  }

  const cfg = selectedGame.config;
  const step = cfg.decimals === 0 ? "1" : (1 / 10 ** cfg.decimals).toFixed(cfg.decimals);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    const parsedScore = Number(score);
    if (!score.trim() || !Number.isFinite(parsedScore)) {
      setErrorMsg("Please enter a valid numeric score.");
      return;
    }
    if (cfg.min_score !== null && parsedScore < Number(cfg.min_score)) {
      setErrorMsg(`Score must be at least ${cfg.min_score}.`);
      return;
    }
    if (cfg.max_score !== null && parsedScore > Number(cfg.max_score)) {
      setErrorMsg(`Score must be at most ${cfg.max_score}.`);
      return;
    }
    if (cfg.require_notes && !notes.trim()) {
      setErrorMsg("Notes are required for this game.");
      return;
    }

    try {
      const created = await createMutation.mutateAsync({
        game_id: selectedGame.id,
        score: score.trim(),
        notes: notes.trim() || undefined,
        extra_data: extraData,
        played_at: playedAt ? new Date(playedAt).toISOString() : undefined,
      });
      setScore("");
      setNotes("");
      setExtraData({});
      setPlayedAt(toLocalDateTimeInput(new Date()));
      setSuccessMsg(
        created.status === "pending"
          ? "Score submitted and queued for admin approval."
          : "Score submitted and live on the leaderboard!"
      );
      onSuccess?.();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Failed to submit score.");
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div>
        <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-400">
          Game
        </label>
        <select
          value={selectedGame.id}
          onChange={(e) => {
            setGameId(e.target.value);
            setExtraData({});
            setErrorMsg(null);
          }}
          className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
        >
          {games.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-400">
            Score {cfg.score_unit ? `(${cfg.score_unit})` : ""}
          </label>
          <input
            type="number"
            step={step}
            min={cfg.min_score ?? undefined}
            max={cfg.max_score ?? undefined}
            required
            value={score}
            onChange={(e) => setScore(e.target.value)}
            placeholder={cfg.decimals === 0 ? "100" : "95.50"}
            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white tabular-nums focus:border-indigo-500 focus:outline-none"
          />
          {(cfg.min_score !== null || cfg.max_score !== null) && (
            <p className="mt-1 text-xs text-slate-400">
              Allowed range: {cfg.min_score ?? "−∞"} to {cfg.max_score ?? "+∞"}
            </p>
          )}
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-400">
            Played At
          </label>
          <input
            type="datetime-local"
            value={playedAt}
            onChange={(e) => setPlayedAt(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>

      {cfg.custom_fields.length > 0 && (
        <div className="grid gap-3 rounded-lg border border-slate-800 bg-slate-900/50 p-3 sm:grid-cols-2">
          {cfg.custom_fields.map((field) => (
            <div key={field.key}>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                {field.label}
                {field.required ? " *" : ""}
              </label>
              {field.field_type === "select" ? (
                <select
                  required={field.required}
                  value={extraData[field.key] ?? ""}
                  onChange={(e) =>
                    setExtraData((prev) => ({ ...prev, [field.key]: e.target.value }))
                  }
                  className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-sm text-white"
                >
                  <option value="">Select…</option>
                  {field.options.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type={field.field_type === "number" ? "number" : "text"}
                  required={field.required}
                  value={extraData[field.key] ?? ""}
                  onChange={(e) =>
                    setExtraData((prev) => ({ ...prev, [field.key]: e.target.value }))
                  }
                  className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-sm text-white"
                />
              )}
            </div>
          ))}
        </div>
      )}

      <div>
        <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-400">
          Notes {cfg.require_notes ? "(Required)" : "(Optional)"}
        </label>
        <textarea
          rows={2}
          required={cfg.require_notes}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Match context, map, verification link, etc."
          className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
        />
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

      <div className="flex items-center justify-between pt-1">
        <span className="text-xs text-slate-400">
          {cfg.auto_approve ? "Auto-approved" : "Pending admin review"} ·{" "}
          {cfg.edit_window_hours > 0
            ? `${cfg.edit_window_hours}h self-edit window`
            : "Locked after submit"}
        </span>
        <button
          type="submit"
          disabled={createMutation.isPending}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 disabled:opacity-50"
        >
          {createMutation.isPending ? "Submitting…" : "Submit Score"}
        </button>
      </div>
    </form>
  );
}

export function SubmitScoreModal({
  open,
  onClose,
  games,
  initialGameId,
}: {
  open: boolean;
  onClose: () => void;
  games: Game[];
  initialGameId?: string;
}) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Submit a Score</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <SubmitScoreForm
          games={games}
          initialGameId={initialGameId}
          onSuccess={() => {
            setTimeout(onClose, 600);
          }}
        />
      </div>
    </div>
  );
}
