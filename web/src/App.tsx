import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Box,
  CalendarCheck,
  FolderCheck,
  Layers,
  Loader2,
  LogOut,
  Map as MapIcon,
  MessageSquareWarning,
} from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";

import { Badge, Button } from "@/components/ui";
import { ApiError, api, UNAUTHORIZED_EVENT } from "@/lib/api";
import { AuthContext, type AuthState, hasRole, useAuth } from "@/lib/auth";
import { discardIssue } from "@/lib/outbox";
import { useOutbox } from "@/lib/useOutbox";
import { DesignSamplePage } from "@/pages/DesignSamplePage";
import { IntakePage } from "@/pages/IntakePage";
import { IssuePage } from "@/pages/IssuePage";
import { IssuesPage } from "@/pages/IssuesPage";
import { LoginPage } from "@/pages/LoginPage";
import { PackagesPage } from "@/pages/PackagesPage";
import { PlanPage } from "@/pages/PlanPage";
import { StatusPage } from "@/pages/StatusPage";
import { TodayPage } from "@/pages/TodayPage";
import { WorkspacePage } from "@/pages/WorkspacePage";

const queryClient = new QueryClient();

/** Public printed-QR route: renders without login so contractors can check a sheet. */
function PublicQrLayout() {
  return (
    <div className="min-h-screen bg-ground text-ink">
      <main className="mx-auto max-w-screen-2xl px-4 py-6 sm:px-6">
        <Routes>
          <Route path="/status/:pkg/:version" element={<StatusPage />} />
        </Routes>
      </main>
    </div>
  );
}

function AuthGate() {
  const location = useLocation();
  const qc = useQueryClient();
  const isQrRoute = location.pathname.startsWith("/status/");
  const meQ = useQuery({
    queryKey: ["me"],
    queryFn: api.me,
    enabled: !isQrRoute,
    retry: (count, err) => !(err instanceof ApiError && err.status === 401) && count < 2,
    staleTime: 5 * 60_000,
  });

  useEffect(() => {
    const onUnauthorized = () => void qc.invalidateQueries({ queryKey: ["me"] });
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [qc]);

  const authState = useMemo<AuthState>(
    () => ({
      user: meQ.data ?? null,
      logout: () => {
        void api.logout().finally(() => {
          qc.clear();
          void qc.invalidateQueries({ queryKey: ["me"] });
        });
      },
    }),
    [meQ.data, qc],
  );

  if (isQrRoute) return <PublicQrLayout />;
  if (meQ.isPending) {
    return (
      <div className="flex min-h-screen items-center justify-center text-ink-3">
        <Loader2 className="size-5 animate-spin" aria-label="Загрузка" />
      </div>
    );
  }
  if (!meQ.data) {
    return (
      <LoginPage
        onLoggedIn={(me) => {
          // Sent here from a page outside the portal (the Pascal gateway): go back to it.
          const next = new URLSearchParams(window.location.search).get("next");
          if (next?.startsWith("/") && !next.startsWith("//")) {
            window.location.assign(next);
            return;
          }
          qc.setQueryData(["me"], me);
          void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "me" });
        }}
      />
    );
  }
  return (
    <AuthContext.Provider value={authState}>
      {/* The design code's sample page brings its own layout. */}
      {location.pathname.startsWith("/design") ? <DesignSamplePage /> : <ShellLayout />}
    </AuthContext.Provider>
  );
}

function ShellLayout() {
  const location = useLocation();
  const qc = useQueryClient();
  const { user, logout } = useAuth();
  const isQrRoute = location.pathname.startsWith("/status/");
  const healthQ = useQuery({ queryKey: ["health"], queryFn: api.health });
  const jobsQ = useQuery({
    queryKey: ["jobs"],
    queryFn: api.listJobs,
    refetchInterval: (query) => {
      const list = query.state.data ?? [];
      return list.some((j) => j.status !== "succeeded" && j.status !== "failed") ? 1500 : 15000;
    },
  });

  const activeJob = (jobsQ.data ?? []).find((j) => j.status !== "succeeded" && j.status !== "failed");
  const prevActiveId = useRef<string | null>(null);

  useEffect(() => {
    if (activeJob) {
      prevActiveId.current = activeJob.id;
    } else if (prevActiveId.current) {
      prevActiveId.current = null;
      void qc.invalidateQueries({ queryKey: ["geometry"] });
      void qc.invalidateQueries({ queryKey: ["eh-section"] });
      void qc.invalidateQueries({ queryKey: ["packages"] });
      void qc.invalidateQueries({ queryKey: ["bom-preview"] });
      void qc.invalidateQueries({ queryKey: ["rev-diff"] });
      void qc.invalidateQueries({ queryKey: ["rfcs"] });
      void qc.invalidateQueries({ queryKey: ["issues"] });
      void qc.invalidateQueries({ queryKey: ["activity"] });
      void qc.invalidateQueries({ queryKey: ["lidar-scans"] });
    }
  }, [activeJob, qc]);

  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const myMoves = (issuesQ.data ?? []).filter(
    (i) => i.ball_is_mine && (i.status === "open" || i.status === "proposed"),
  ).length;
  const outbox = useOutbox();

  const navItems = [
    { to: "/", label: "Сегодня", icon: CalendarCheck },
    { to: "/model", label: "Модель", icon: Box },
    { to: "/documents", label: "Документы", icon: FolderCheck },
    { to: "/issues", label: "Замечания", icon: MessageSquareWarning, count: myMoves },
  ];
  // Phones: the site plan replaces the desktop model workspace.
  const phoneNavItems = [
    navItems[0],
    { to: "/plan", label: "План", icon: MapIcon },
    navItems[2],
    navItems[3],
  ];
  const tools = [
    ["FreeCAD", healthQ.data?.freecad_available],
    ["Blender", healthQ.data?.blender_available],
    ["WireViz", healthQ.data?.wireviz_available],
    ["Pascal", healthQ.data?.pascal_cli_available],
  ] as const;
  const toolsReady = tools.filter(([, ok]) => ok).length;

  return (
    <div className="min-h-screen bg-ground text-ink">
      {!isQrRoute && (
        <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur">
          <div className="mx-auto flex max-w-screen-2xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <div className="flex items-center gap-3">
              <div className="flex size-9 items-center justify-center rounded-lg bg-brand text-on-brand">
                <Layers className="size-5" />
              </div>
              <span className="text-body font-bold tracking-tight text-ink">Karkas Desk</span>
            </div>

            <nav aria-label="Разделы" className="hidden items-center gap-1 md:flex">
              {navItems.map(({ to, label, icon: Icon, count }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === "/"}
                  className={({ isActive }) =>
                    `inline-flex min-h-control items-center gap-2 whitespace-nowrap rounded-md px-3 text-body-sm font-medium transition-colors ${
                      isActive ? "bg-brand text-on-brand" : "text-ink-2 hover:bg-sunken"
                    }`
                  }
                >
                  <Icon className="size-4" aria-hidden="true" />
                  {label}
                  {count ? <CountDot count={count} /> : null}
                </NavLink>
              ))}
            </nav>

            <div className="hidden items-center gap-2 lg:flex">
              {activeJob && (
                <Badge variant="info">
                  <Loader2 className="size-3 animate-spin" />
                  {activeJob.progress_pct}% · {activeJob.step_message}
                </Badge>
              )}
              {healthQ.data && hasRole(user, "gip") && (
                <Badge
                  variant={toolsReady === tools.length ? "ok" : "attention"}
                  title={tools.map(([name, ok]) => `${name}: ${ok ? "готов" : "недоступен"}`).join("\n")}
                >
                  Инструменты {toolsReady}/{tools.length}
                </Badge>
              )}
            </div>

            {user && (
              <div className="flex items-center gap-2">
                <div className="hidden text-right leading-tight sm:block">
                  <div className="text-caption font-semibold text-ink">{user.name}</div>
                  <div className="text-caption text-ink-3">{user.role_label}</div>
                </div>
                {user.auth_enabled && (
                  <Button size="sm" variant="secondary" onClick={logout} aria-label="Выйти">
                    <LogOut className="size-3.5" />
                  </Button>
                )}
              </div>
            )}
          </div>
          <OutboxBanner outbox={outbox} />
        </header>
      )}

      <main className="mx-auto max-w-screen-2xl px-4 pb-28 pt-6 sm:px-6 md:pb-6">
        <Routes>
          <Route path="/" element={<TodayPage />} />
          <Route path="/model" element={<WorkspacePage />} />
          <Route path="/plan" element={<PlanPage />} />
          <Route path="/intake" element={<IntakePage />} />
          <Route path="/documents" element={<PackagesPage />} />
          <Route path="/issues" element={<IssuesPage />} />
          <Route path="/issues/:issueId" element={<IssuePage />} />
          <Route path="/packages" element={<Navigate to="/documents" replace />} />
          <Route path="/rfc" element={<Navigate to="/issues" replace />} />
          <Route path="/status/:pkg/:version" element={<StatusPage />} />
          {/* Unknown or old addresses (e.g. /login after signing in) lead home, not to a blank page. */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>

      {!isQrRoute && (
        <nav
          aria-label="Разделы"
          className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
        >
          {phoneNavItems.map(({ to, label, icon: Icon, count }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `relative flex min-h-15 flex-col items-center justify-center gap-1 text-caption font-medium ${
                  isActive ? "text-ink" : "text-ink-3"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon className={`size-5 ${isActive ? "stroke-[2.5]" : ""}`} aria-hidden="true" />
                  <span className={isActive ? "font-bold" : ""}>{label}</span>
                  {count ? (
                    <span className="absolute left-1/2 top-1 ml-2">
                      <CountDot count={count} />
                    </span>
                  ) : null}
                </>
              )}
            </NavLink>
          ))}
        </nav>
      )}
    </div>
  );
}

function CountDot({ count }: { count: number }) {
  return (
    <span
      className="inline-flex min-w-5 items-center justify-center rounded-full bg-attention-ink px-2 text-caption font-bold leading-5 text-on-brand"
      aria-label={`ваш ход: ${count}`}
    >
      {count}
    </span>
  );
}

function OutboxBanner({ outbox }: { outbox: ReturnType<typeof useOutbox> }) {
  if (outbox.items.length === 0) return null;
  return (
    <div className="border-t border-attention-tint bg-attention-tint" role="status">
      <div className="mx-auto flex max-w-screen-2xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 text-body-sm text-attention-ink sm:px-6">
        {outbox.waiting > 0 && (
          <>
            <span>
              Ждут отправки с этого устройства: <strong>{outbox.waiting}</strong>. Уйдут, когда
              появится связь.
            </span>
            <Button size="sm" variant="secondary" onClick={() => void outbox.flush()}>
              Отправить сейчас
            </Button>
          </>
        )}
        {outbox.failed.map((item) => (
          <span key={item.clientId} className="flex flex-wrap items-center gap-2">
            Не отправлено «{item.title}»: {item.error}
            <Button size="sm" variant="secondary" onClick={() => void discardIssue(item.clientId)}>
              Удалить
            </Button>
          </span>
        ))}
      </div>
    </div>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthGate />
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
