import { LogIn, LogOut, PlusCircle, Shield, Trophy, Users } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuthMe, useDevPersonas, useDevSwitch, useLogout } from "../api/hooks";
import { RankdLogo } from "./RankdLogo";

export function Layout({ children }: { children: ReactNode }) {
  const location = useLocation();
  const { data: auth, isLoading: authLoading } = useAuthMe();
  const user = auth?.user ?? null;
  const devBypass = auth?.dev_auth_bypass ?? false;
  const oidcEnforced = Boolean(auth?.oidc_configured && !devBypass);
  const hasAuthError = new URLSearchParams(location.search).has("auth_error");

  const { data: personas } = useDevPersonas(devBypass);
  const devSwitch = useDevSwitch();
  const logout = useLogout();

  const navLinkClass = (active: boolean) =>
    `inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
      active
        ? "bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-500/40"
        : "text-slate-300 hover:bg-slate-800 hover:text-white"
    }`;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {devBypass && (
        <div className="border-b border-amber-500/30 bg-amber-950/50 px-4 py-2 text-xs text-amber-200">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-medium">
              <Users className="h-3.5 w-3.5 text-amber-400" />
              <span>DEV_AUTH_BYPASS active — Switch persona:</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {(personas ?? []).map((p) => {
                const isCurrent = user?.id === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    disabled={devSwitch.isPending}
                    onClick={() => devSwitch.mutate(p.id)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      isCurrent
                        ? "bg-amber-400 text-slate-950"
                        : "bg-slate-900/80 text-amber-100 hover:bg-amber-500/20"
                    }`}
                  >
                    {p.display_name}
                    {p.is_admin ? " (Admin)" : ""}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3">
          <div className="flex items-center gap-6">
            <Link
              to="/"
              className="group flex items-center gap-2.5 text-lg font-bold tracking-tight text-white"
            >
              <RankdLogo className="h-9 w-9 shrink-0 drop-shadow-sm transition-transform duration-200 group-hover:scale-105" />
              <span>Rankd</span>
            </Link>

            {user && (
              <nav className="flex items-center gap-1">
                <Link
                  to="/"
                  className={navLinkClass(
                    location.pathname === "/" || location.pathname.startsWith("/games/")
                  )}
                >
                  <Trophy className="h-4 w-4" />
                  Leaderboards
                </Link>
                <Link to="/submit" className={navLinkClass(location.pathname === "/submit")}>
                  <PlusCircle className="h-4 w-4" />
                  Submit Score
                </Link>
                {user.is_admin && (
                  <Link to="/admin" className={navLinkClass(location.pathname.startsWith("/admin"))}>
                    <Shield className="h-4 w-4" />
                    Admin
                  </Link>
                )}
              </nav>
            )}
          </div>

          <div className="flex items-center gap-3">
            {user ? (
              <>
                <div className="hidden text-right sm:block">
                  <div className="text-sm font-medium text-white">{user.display_name}</div>
                  <div className="text-xs text-slate-400">
                    @{user.username}
                    {user.is_admin ? " · Admin" : ""}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={logout.isPending}
                  onClick={() => logout.mutate()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 disabled:opacity-50"
                >
                  <LogOut className="h-4 w-4" />
                  {logout.isPending ? "Signing out…" : "Sign out"}
                </button>
              </>
            ) : (
              !authLoading &&
              (!oidcEnforced || hasAuthError) && (
                <a
                  href={`/api/auth/login?next=${encodeURIComponent(location.pathname)}`}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-500"
                >
                  <LogIn className="h-4 w-4" />
                  Sign in
                </a>
              )
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
    </div>
  );
}
