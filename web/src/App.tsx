import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { Box, FolderCheck, Layers, Loader2, LogOut, MessageSquareWarning } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { BrowserRouter, NavLink, Route, Routes, useLocation } from "react-router-dom";

import { Badge, Button } from "@/components/ui";
import { ApiError, api, UNAUTHORIZED_EVENT } from "@/lib/api";
import { AuthContext, type AuthState, useAuth } from "@/lib/auth";
import { IntakePage } from "@/pages/IntakePage";
import { IssuePage } from "@/pages/IssuePage";
import { IssuesPage } from "@/pages/IssuesPage";
import { LoginPage } from "@/pages/LoginPage";
import { PackagesPage } from "@/pages/PackagesPage";
import { RfcPage } from "@/pages/RfcPage";
import { StatusPage } from "@/pages/StatusPage";
import { WorkspacePage } from "@/pages/WorkspacePage";

const queryClient = new QueryClient();

/** Public printed-QR route: renders without login so contractors can check a sheet. */
function PublicQrLayout() {
  return (
    <div className="min-h-screen bg-stone-50 text-stone-900">
      <main className="mx-auto max-w-[1600px] px-4 py-5 sm:px-6">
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
      <div className="flex min-h-screen items-center justify-center text-stone-500">
        <Loader2 className="size-5 animate-spin" aria-label="Загрузка" />
      </div>
    );
  }
  if (!meQ.data) {
    return (
      <LoginPage
        onLoggedIn={(me) => {
          qc.setQueryData(["me"], me);
          void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "me" });
        }}
      />
    );
  }
  return (
    <AuthContext.Provider value={authState}>
      <ShellLayout />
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
      return list.some((j) => j.status === "queued" || j.status === "running") ? 1500 : 15000;
    },
  });

  const activeJob = (jobsQ.data ?? []).find((j) => j.status === "running" || j.status === "queued");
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
    }
  }, [activeJob, qc]);

  const navItems = [
    { to: "/", label: "Рабочее место", icon: Layers },
    { to: "/intake", label: "Паспорт и 3D", icon: Box },
    { to: "/packages", label: "Пакеты", icon: FolderCheck },
    { to: "/issues", label: "Замечания", icon: MessageSquareWarning },
  ];

  return (
    <div className="min-h-screen bg-stone-50 text-stone-900">
      {!isQrRoute && (
        <header className="sticky top-0 z-30 border-b border-stone-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
            <div className="flex items-center gap-3">
              <div className="flex size-9 items-center justify-center rounded-xl bg-slate-900 text-white">
                <Layers className="size-5" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-base font-bold tracking-tight text-stone-900">
                    Karkas Desk
                  </span>
                  <Badge variant="green">v0.2</Badge>
                </div>
                <p className="text-[11px] text-stone-500">ISO 19650 · Pascal · WireViz · ИИ-ГИП</p>
              </div>
            </div>

            <nav className="flex flex-wrap items-center gap-1">
              {navItems.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === "/"}
                  className={({ isActive }) =>
                    `inline-flex min-h-[38px] items-center gap-1.5 rounded-lg px-3 text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-slate-900 text-white"
                        : "text-stone-700 hover:bg-stone-100"
                    }`
                  }
                >
                  <Icon className="size-4" />
                  {label}
                </NavLink>
              ))}
            </nav>

            <div className="hidden items-center gap-1.5 lg:flex">
              {activeJob && (
                <Badge variant="blue">
                  <Loader2 className="size-3 animate-spin" />
                  {activeJob.progress_pct}% · {activeJob.step_message}
                </Badge>
              )}
              <Badge variant={healthQ.data?.freecad_available ? "green" : "amber"}>
                FreeCAD
              </Badge>
              <Badge variant={healthQ.data?.blender_available ? "green" : "amber"}>
                Blender
              </Badge>
              <Badge variant={healthQ.data?.wireviz_available ? "green" : "amber"}>
                WireViz
              </Badge>
              <Badge variant={healthQ.data?.pascal_cli_available ? "green" : "amber"}>
                Pascal
              </Badge>
            </div>

            {user && (
              <div className="flex items-center gap-2">
                <div className="text-right leading-tight">
                  <div className="text-xs font-semibold text-stone-900">{user.name}</div>
                  <div className="text-[11px] text-stone-500">{user.role_label}</div>
                </div>
                {user.auth_enabled && (
                  <Button size="sm" variant="outline" onClick={logout} aria-label="Выйти">
                    <LogOut className="size-3.5" />
                  </Button>
                )}
              </div>
            )}
          </div>
        </header>
      )}

      <main className="mx-auto max-w-[1600px] px-4 py-5 sm:px-6">
        <Routes>
          <Route path="/" element={<WorkspacePage />} />
          <Route path="/intake" element={<IntakePage />} />
          <Route path="/packages" element={<PackagesPage />} />
          <Route path="/issues" element={<IssuesPage />} />
          <Route path="/issues/:issueId" element={<IssuePage />} />
          <Route path="/rfc" element={<RfcPage />} />
          <Route path="/status/:pkg/:version" element={<StatusPage />} />
        </Routes>
      </main>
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
