import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Loader2, Lock, LogIn, Users } from "lucide-react";
import type { ReactNode } from "react";
import { useEffect, useMemo, useRef } from "react";
import { useLocation } from "react-router-dom";
import { AUTH_UNAUTHORIZED_EVENT } from "../api/client";
import { useAuthMe, useDevPersonas, useDevSwitch } from "../api/hooks";
import type { AuthMeResponse } from "../types/api";

const AUTO_REDIRECT_STORAGE_KEY = "rankd_oidc_auto_redirect_attempts";
const AUTO_REDIRECT_WINDOW_MS = 10_000;
const MAX_AUTO_REDIRECT_ATTEMPTS = 3;

const AUTH_ERROR_MESSAGES: Record<string, string> = {
  oidc_denied: "Sign-in was cancelled or denied by the identity provider.",
  oidc_failed: "Single Sign-On could not be completed. Please try signing in again.",
  account_disabled: "Your account has been disabled by an administrator.",
  invalid_state: "Your sign-in session expired. Please try signing in again.",
};

function buildSafeNextPath(pathname: string, search: string): string {
  const params = new URLSearchParams(search);
  params.delete("auth_error");
  params.delete("logged_out");
  const qs = params.toString();
  const basePath = pathname.startsWith("/") && !pathname.startsWith("//") ? pathname : "/";
  return qs ? `${basePath}?${qs}` : basePath;
}

function getRecentRedirectAttempts(): number[] {
  try {
    const raw = window.sessionStorage.getItem(AUTO_REDIRECT_STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const cutoff = Date.now() - AUTO_REDIRECT_WINDOW_MS;
    return parsed.filter((ts): ts is number => typeof ts === "number" && Number.isFinite(ts) && ts > cutoff);
  } catch {
    return [];
  }
}

function isRedirectLoopDetected(): boolean {
  return getRecentRedirectAttempts().length >= MAX_AUTO_REDIRECT_ATTEMPTS;
}

function recordRedirectAttempt(): void {
  try {
    const recent = getRecentRedirectAttempts();
    recent.push(Date.now());
    window.sessionStorage.setItem(AUTO_REDIRECT_STORAGE_KEY, JSON.stringify(recent));
  } catch {
    // Ignore storage failures in restricted browsing contexts
  }
}

function clearRedirectAttempts(): void {
  try {
    window.sessionStorage.removeItem(AUTO_REDIRECT_STORAGE_KEY);
  } catch {
    // Ignore storage failures in restricted browsing contexts
  }
}

export function AuthGate({ children }: { children: ReactNode }) {
  const location = useLocation();
  const qc = useQueryClient();
  const { data: auth, isLoading } = useAuthMe();
  const devBypass = auth?.dev_auth_bypass ?? false;
  const { data: personas } = useDevPersonas(devBypass && !auth?.user);
  const devSwitch = useDevSwitch();
  const hasTriggeredRedirectRef = useRef(false);

  useEffect(() => {
    if (auth?.user) {
      hasTriggeredRedirectRef.current = false;
      clearRedirectAttempts();
    }
  }, [auth?.user]);

  useEffect(() => {
    const onUnauthorized = () => {
      qc.removeQueries({
        predicate: (query) => query.queryKey[0] !== "auth",
      });
      qc.setQueryData<AuthMeResponse | undefined>(["auth", "me"], (prev) =>
        prev ? { ...prev, user: null } : prev
      );
      void qc.invalidateQueries({ queryKey: ["auth", "me"] });
    };
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
  }, [qc]);

  const searchParams = useMemo(() => new URLSearchParams(location.search), [location.search]);
  const authErrorCode = searchParams.get("auth_error");
  const loggedOut = searchParams.get("logged_out") === "1";

  const nextPath = useMemo(
    () => buildSafeNextPath(location.pathname, location.search),
    [location.pathname, location.search]
  );
  const loginUrl = `/api/auth/login?next=${encodeURIComponent(nextPath)}`;

  const shouldAutoRedirect = Boolean(
    !isLoading &&
      auth &&
      auth.user === null &&
      auth.oidc_configured &&
      !auth.dev_auth_bypass &&
      !authErrorCode &&
      !isRedirectLoopDetected()
  );

  useEffect(() => {
    if (!shouldAutoRedirect || hasTriggeredRedirectRef.current) return;
    hasTriggeredRedirectRef.current = true;
    recordRedirectAttempt();
    window.location.replace(loginUrl);
  }, [shouldAutoRedirect, loginUrl]);

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 py-20 text-sm text-slate-400">
        <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
        <span>Checking authentication…</span>
      </div>
    );
  }

  if (auth?.user) {
    return <>{children}</>;
  }

  if (shouldAutoRedirect) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-slate-800 bg-slate-900/60 p-10 text-center">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-500/20 text-indigo-400 ring-1 ring-indigo-500/30">
          <Loader2 className="h-7 w-7 animate-spin" />
        </div>
        <h1 className="text-2xl font-bold text-white">Redirecting to Single Sign-On…</h1>
        <p className="mt-2 text-sm text-slate-400">
          Taking you to your identity provider to sign in to Rankd.
        </p>
        <div className="mt-6 flex justify-center">
          <a
            href={loginUrl}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
          >
            <LogIn className="h-4 w-4" />
            Continue to Sign in
          </a>
        </div>
      </div>
    );
  }

  const errorBanner = authErrorCode
    ? (AUTH_ERROR_MESSAGES[authErrorCode] ??
      "Authentication failed. Please try signing in again.")
    : null;

  return (
    <div className="mx-auto max-w-lg rounded-2xl border border-slate-800 bg-slate-900/60 p-10 text-center">
      <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-500/20 text-indigo-400 ring-1 ring-indigo-500/30">
        <Lock className="h-7 w-7" />
      </div>
      <h1 className="text-2xl font-bold text-white">Sign in to Rankd</h1>
      <p className="mt-2 text-sm text-slate-400">
        Authenticate to view leaderboards, submit scores, and manage games.
      </p>

      {errorBanner && (
        <div className="mt-5 flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-left text-xs text-rose-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{errorBanner}</span>
        </div>
      )}

      {loggedOut && !errorBanner && (
        <div className="mt-5 flex items-center justify-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-950/30 px-4 py-2.5 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          <span>You have been signed out.</span>
        </div>
      )}

      {(auth?.oidc_configured || !devBypass) && (
        <div className="mt-6 flex justify-center">
          <a
            href={loginUrl}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
          >
            <LogIn className="h-4 w-4" />
            Sign in
          </a>
        </div>
      )}

      {devBypass && (personas?.length ?? 0) > 0 && (
        <div className="mt-6 border-t border-slate-800 pt-5">
          <div className="mb-3 flex items-center justify-center gap-1.5 text-xs font-medium text-amber-300">
            <Users className="h-3.5 w-3.5" />
            <span>Development Bypass — Choose a persona:</span>
          </div>
          <div className="flex flex-wrap justify-center gap-2">
            {(personas ?? []).map((p) => (
              <button
                key={p.id}
                type="button"
                disabled={devSwitch.isPending}
                onClick={() => devSwitch.mutate(p.id)}
                className="rounded-lg border border-amber-500/30 bg-amber-950/40 px-3 py-1.5 text-xs font-medium text-amber-100 transition hover:bg-amber-500/20 disabled:opacity-50"
              >
                {p.display_name}
                {p.is_admin ? " (Admin)" : ""}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
