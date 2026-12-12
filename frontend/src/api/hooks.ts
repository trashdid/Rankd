import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "./client";
import type {
  AuthMeResponse,
  DevPersona,
  EloLeaderboardResponse,
  Game,
  GameCreateInput,
  GameTemplate,
  LeaderboardResponse,
  LogoutResponse,
  Submission,
  SubmissionStatus,
  Team,
  TeamMember,
  Timeframe,
  User,
} from "../types/api";

export function useAuthMe() {
  return useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<AuthMeResponse>("/api/auth/me"),
    staleTime: 30_000,
  });
}

export function useDevPersonas(enabled: boolean) {
  return useQuery({
    queryKey: ["auth", "dev-users"],
    queryFn: () => apiFetch<DevPersona[]>("/api/auth/dev-users"),
    enabled,
  });
}

export function useDevSwitch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) =>
      apiFetch<User>("/api/auth/dev-switch", {
        method: "POST",
        body: JSON.stringify({ user_id: userId }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries();
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: () => apiFetch<LogoutResponse>("/api/auth/logout", { method: "POST" }),
    onSuccess: (data) => {
      const auth = qc.getQueryData<AuthMeResponse>(["auth", "me"]);
      qc.removeQueries({
        predicate: (query) => query.queryKey[0] !== "auth",
      });

      if (data.logout_url) {
        window.location.replace(data.logout_url);
        return;
      }

      if (auth?.oidc_configured && !auth.dev_auth_bypass) {
        window.location.replace("/api/auth/login");
        return;
      }

      qc.setQueryData<AuthMeResponse | undefined>(["auth", "me"], (prev) =>
        prev ? { ...prev, user: null } : prev
      );
      void qc.invalidateQueries({ queryKey: ["auth", "me"] });
      navigate("/?logged_out=1", { replace: true });
    },
  });
}

export function useGameTemplates() {
  return useQuery({
    queryKey: ["game-templates"],
    queryFn: () => apiFetch<GameTemplate[]>("/api/game-templates"),
    staleTime: 300_000,
  });
}

export function useGames(enabled = true) {
  return useQuery({
    queryKey: ["games"],
    queryFn: () => apiFetch<Game[]>("/api/games"),
    enabled,
  });
}

export function useLeaderboard(slug: string | undefined, timeframe: Timeframe, enabled = true) {
  return useQuery({
    queryKey: ["leaderboard", slug, timeframe],
    queryFn: () =>
      apiFetch<LeaderboardResponse>(
        `/api/games/${encodeURIComponent(slug ?? "")}/leaderboard?timeframe=${timeframe}`
      ),
    enabled: enabled && Boolean(slug),
  });
}

export function useEloLeaderboard(slug: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["elo-leaderboard", slug],
    queryFn: () =>
      apiFetch<EloLeaderboardResponse>(
        `/api/games/${encodeURIComponent(slug ?? "")}/elo`
      ),
    enabled: enabled && Boolean(slug),
  });
}

export function useMySubmissions(gameId?: string, enabled = true) {
  const qs = gameId ? `?game_id=${encodeURIComponent(gameId)}` : "";
  return useQuery({
    queryKey: ["submissions", "mine", gameId ?? "all"],
    queryFn: () => apiFetch<Submission[]>(`/api/submissions/mine${qs}`),
    enabled,
  });
}

export function useCreateSubmission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      game_id: string;
      score: string;
      notes?: string;
      extra_data?: Record<string, unknown>;
      played_at?: string;
    }) =>
      apiFetch<Submission>("/api/submissions", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["submissions"] });
      void qc.invalidateQueries({ queryKey: ["admin", "submissions"] });
    },
  });
}

export function useUpdateSubmission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: { score?: string; notes?: string; played_at?: string };
    }) =>
      apiFetch<Submission>(`/api/submissions/${id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["submissions"] });
      void qc.invalidateQueries({ queryKey: ["admin", "submissions"] });
    },
  });
}

export function useDeleteSubmission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/api/submissions/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["submissions"] });
      void qc.invalidateQueries({ queryKey: ["admin", "submissions"] });
    },
  });
}

// --- Admin hooks ---

export function useAdminGames(enabled: boolean) {
  return useQuery({
    queryKey: ["admin", "games"],
    queryFn: () => apiFetch<Game[]>("/api/admin/games"),
    enabled,
  });
}

export function useAdminUsers(enabled: boolean) {
  return useQuery({
    queryKey: ["admin", "users"],
    queryFn: () => apiFetch<User[]>("/api/admin/users"),
    enabled,
  });
}

export function useAdminCreateGame() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: GameCreateInput) =>
      apiFetch<Game>("/api/admin/games", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["games"] });
      void qc.invalidateQueries({ queryKey: ["admin", "games"] });
    },
  });
}

export function useAdminUpdateGame() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: Partial<Omit<GameCreateInput, "slug">>;
    }) =>
      apiFetch<Game>(`/api/admin/games/${id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["games"] });
      void qc.invalidateQueries({ queryKey: ["admin", "games"] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
    },
  });
}

export function useAdminDeleteGame() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/api/admin/games/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["games"] });
      void qc.invalidateQueries({ queryKey: ["admin", "games"] });
    },
  });
}

export function useAdminTeams(gameId: string | undefined) {
  return useQuery({
    queryKey: ["admin", "teams", gameId],
    queryFn: () => apiFetch<Team[]>(`/api/admin/games/${gameId}/teams`),
    enabled: Boolean(gameId),
  });
}

export function useAdminCreateTeam() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ gameId, name }: { gameId: string; name: string }) =>
      apiFetch<Team>(`/api/admin/games/${gameId}/teams`, {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({ queryKey: ["admin", "teams", vars.gameId] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
    },
  });
}

export function useAdminDeleteTeam() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ teamId }: { teamId: string; gameId: string }) =>
      apiFetch<void>(`/api/admin/teams/${teamId}`, { method: "DELETE" }),
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({ queryKey: ["admin", "teams", vars.gameId] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
    },
  });
}

export function useAdminAssignMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      teamId,
      userId,
      weight,
    }: {
      teamId: string;
      gameId: string;
      userId: string;
      weight?: string;
    }) => {
      const body: { user_id: string; weight?: string } = { user_id: userId };
      if (weight !== undefined) {
        body.weight = weight;
      }
      return apiFetch<TeamMember>(`/api/admin/teams/${teamId}/members`, {
        method: "PUT",
        body: JSON.stringify(body),
      });
    },
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({ queryKey: ["admin", "teams", vars.gameId] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
    },
  });
}

export function useAdminUpdateMemberWeight() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      memberId,
      weight,
    }: {
      memberId: string;
      gameId: string;
      weight: string;
    }) =>
      apiFetch<TeamMember>(`/api/admin/team-members/${memberId}`, {
        method: "PATCH",
        body: JSON.stringify({ weight }),
      }),
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({ queryKey: ["admin", "teams", vars.gameId] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
    },
  });
}

export function useAdminRemoveMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ memberId }: { memberId: string; gameId: string }) =>
      apiFetch<void>(`/api/admin/team-members/${memberId}`, { method: "DELETE" }),
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({ queryKey: ["admin", "teams", vars.gameId] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
    },
  });
}

export function useAdminSubmissions(filters: {
  gameId?: string;
  status?: SubmissionStatus | "";
}) {
  const params = new URLSearchParams();
  if (filters.gameId) params.set("game_id", filters.gameId);
  if (filters.status) params.set("status", filters.status);
  const qs = params.toString() ? `?${params.toString()}` : "";
  return useQuery({
    queryKey: ["admin", "submissions", filters.gameId ?? "all", filters.status ?? "all"],
    queryFn: () => apiFetch<Submission[]>(`/api/admin/submissions${qs}`),
  });
}

export function useAdminUpdateSubmission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: { score?: string; notes?: string; status?: SubmissionStatus };
    }) =>
      apiFetch<Submission>(`/api/admin/submissions/${id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["admin", "submissions"] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["submissions"] });
    },
  });
}

export function useAdminDeleteSubmission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/api/admin/submissions/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["admin", "submissions"] });
      void qc.invalidateQueries({ queryKey: ["leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["elo-leaderboard"] });
      void qc.invalidateQueries({ queryKey: ["submissions"] });
    },
  });
}
