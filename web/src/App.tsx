import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Box,
  FileText,
  FolderOpen,
  Inbox,
  LayoutDashboard,
  ListChecks,
  Loader2,
  LogOut,
  MessageSquare,
  Sun,
  Users,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";

import { AssistantSheet } from "@/components/AssistantSheet";
import { type NavItem, WorkspaceLayout } from "@/components/layout";
import { RestartNotice } from "@/components/RestartNotice";
import { TemplateNotice } from "@/components/TemplateNotice";
import { Badge, Button } from "@/components/ui";
import { ApiError, api, UNAUTHORIZED_EVENT } from "@/lib/api";
import { shortObjectName } from "@/lib/glossary";
import { AskContext } from "@/lib/ask";
import { AuthContext, type AuthState, hasRole, useAuth } from "@/lib/auth";
import { discardIssue } from "@/lib/outbox";
import { useOutbox } from "@/lib/useOutbox";
import { AiDeskPage } from "@/pages/AiDeskPage";
import { AiRoutinesPage } from "@/pages/AiRoutinesPage";
import { NotificationBell, NotificationsPage } from "@/pages/NotificationsPage";
import { DesignSamplePage } from "@/pages/DesignSamplePage";
import { IssuePage } from "@/pages/IssuePage";
import { IssuesPage } from "@/pages/IssuesPage";
import { JoinPage } from "@/pages/JoinPage";
import { LoginPage } from "@/pages/LoginPage";
import { DocumentsPage } from "@/pages/DocumentsPage";
import { ModelPage } from "@/pages/ModelPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { GatePage } from "@/pages/GatePage";
import { HelpPage } from "@/pages/HelpPage";
import { TeamPage } from "@/pages/TeamPage";
import { PackagePage } from "@/pages/PackagePage";
import { SourcePage } from "@/pages/SourcePage";
import { StandardPage } from "@/pages/StandardPage";
import { SheetsPage } from "@/pages/SheetsPage";
import { StatusPage } from "@/pages/StatusPage";
import { TaskPage } from "@/pages/TaskPage";
import { TasksPage } from "@/pages/TasksPage";
import { TodayPage } from "@/pages/TodayPage";

const queryClient = new QueryClient();

/** Public printed-QR route: renders without login so contractors can check a sheet. */
function PublicQrLayout() {
  return (
    <div className="min-h-screen bg-ground text-ink">
      <main className="mx-auto max-w-screen-2xl px-4 py-6 sm:px-6">
        <Routes>
          <Route path="/status/:pkg/:version" element={<StatusPage />} />
          <Route path="/s/:code" element={<SheetsPage />} />
        </Routes>
      </main>
    </div>
  );
}

function AuthGate() {
  const location = useLocation();
  const qc = useQueryClient();
  // Pages an outside person opens without signing in: a printed code, the link of an album.
  const isQrRoute = /^\/(status|s)\//.test(location.pathname);
  // A personal invitation link signs in by itself, whoever was signed in before.
  const isJoin = location.pathname.startsWith("/join/");
  const navigate = useNavigate();
  const meQ = useQuery({
    queryKey: ["me"],
    queryFn: api.me,
    enabled: !isQrRoute && !isJoin,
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
  if (isJoin) {
    return (
      <Routes>
        <Route
          path="/join/:token"
          element={
            <JoinPage
              onJoined={(me) => {
                qc.clear();
                qc.setQueryData(["me"], me);
                navigate("/", { replace: true });
              }}
            />
          }
        />
      </Routes>
    );
  }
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

/** Data every page may show; refreshed when a job finishes or the assistant changes data. */
const DATA_QUERIES = [
  "geometry",
  "object-stage",
  "eh-section",
  "packages",
  "budget",
  "bom-preview",
  "rev-diff",
  "rfcs",
  "issues",
  "activity",
  "lidar-scans",
  "visuals",
  "tasks",
  "task-board",
  "task-results",
  "ai-desk",
  "work-files",
  "plot-objects",
];

function ShellLayout() {
  const qc = useQueryClient();
  const { user, logout } = useAuth();
  const isGip = hasRole(user, "gip");
  const [asking, setAsking] = useState(false);
  const openAsk = useCallback(() => setAsking(true), []);
  const healthQ = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: isGip });
  const passportQ = useQuery({ queryKey: ["passport"], queryFn: api.getPassport });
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
  const refreshData = useCallback(() => {
    for (const key of DATA_QUERIES) void qc.invalidateQueries({ queryKey: [key] });
  }, [qc]);

  useEffect(() => {
    if (activeJob) {
      prevActiveId.current = activeJob.id;
    } else if (prevActiveId.current) {
      prevActiveId.current = null;
      refreshData();
    }
  }, [activeJob, refreshData]);

  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const myMoves = (issuesQ.data ?? []).filter(
    (i) => i.ball_is_mine && (i.status === "open" || i.status === "proposed"),
  ).length;
  const outbox = useOutbox();
  // Assignments are the team's internal work: the client does not see them.
  const team = hasRole(user, "foreman");
  // An outside reviewer reads the object and signs: overview, model, documents, issues, team.
  const reviewer = user?.access === "reviewer";
  const tasksQ = useQuery({ queryKey: ["tasks"], queryFn: () => api.listTasks(), enabled: team });
  const myTasks = (tasksQ.data ?? []).filter((t) => t.my_turn).length;
  const deskQ = useQuery({ queryKey: ["ai-desk"], queryFn: api.getAiDesk, enabled: team });
  const aiWaiting = (deskQ.data?.waiting ?? []).filter((w) => w.my_turn).length;

  const myWork: NavItem = { to: "/", label: "Мои дела", icon: Inbox, count: myMoves + myTasks };
  const model: NavItem = { to: "/model", label: "Модель", icon: Box };
  const documents: NavItem = { to: "/documents", label: "Документы", icon: FileText };
  const issues: NavItem = { to: "/issues", label: "Замечания", icon: MessageSquare, count: myMoves };
  // Order of the design code: Обзор, Задания, Модель, Документы, Замечания, …, Исходные.
  const sections: NavItem[] = [
    { to: "/overview", label: "Обзор", icon: LayoutDashboard },
    ...(team && !reviewer ? [{ to: "/tasks", label: "Задания", icon: ListChecks, count: myTasks }] : []),
    model,
    documents,
    issues,
    ...(team ? [{ to: "/team", label: "Команда", icon: Users }] : []),
    // Sources are written by the foreman (scans, photos) and the ГИП (passport, model).
    ...(team && !reviewer ? [{ to: "/source", label: "Исходные", icon: FolderOpen }] : []),
  ];
  const phoneMain: NavItem[] = [{ ...myWork, label: "Сегодня", icon: Sun }, model, issues, documents];
  const tools = [
    ["FreeCAD", healthQ.data?.freecad_available],
    ["Blender", healthQ.data?.blender_available],
    ["WireViz", healthQ.data?.wireviz_available],
  ] as const;
  const toolsReady = tools.filter(([, ok]) => ok).length;
  const passport = passportQ.data;

  return (
    <WorkspaceLayout
      object={passport ? { code: passport.project_code, name: shortObjectName(passport.object_name) } : undefined}
      top={[myWork]}
      sections={sections}
      ai={team && !reviewer ? { to: "/ai", waiting: aiWaiting } : undefined}
      phoneMain={phoneMain}
      user={user ? { name: user.name, role: user.role_label } : undefined}
      onAsk={reviewer || !hasRole(user, "foreman") ? undefined : () => setAsking(true)}
      banner={<OutboxBanner outbox={outbox} />}
      actions={
        <>
          {activeJob && (
            <Badge variant="info" icon={false} className="hidden lg:inline-flex">
              <Loader2 className="size-3 animate-spin" aria-hidden="true" />
              {activeJob.progress_pct}% · {activeJob.step_message}
            </Badge>
          )}
          {healthQ.data && hasRole(user, "gip") && (
            <Badge
              variant={toolsReady === tools.length ? "ok" : "attention"}
              className="hidden xl:inline-flex"
              title={tools.map(([name, ok]) => `${name}: ${ok ? "готов" : "недоступен"}`).join("\n")}
            >
              Инструменты {toolsReady}/{tools.length}
            </Badge>
          )}
          {hasRole(user, "foreman") && <NotificationBell />}
          {user?.auth_enabled && (
            <Button size="icon" variant="quiet" onClick={logout} aria-label="Выйти">
              <LogOut aria-hidden="true" />
            </Button>
          )}
        </>
      }
    >
      <AskContext.Provider value={openAsk}>
      <RestartNotice />
      {isGip && <TemplateNotice />}
      <Routes>
        <Route path="/" element={<TodayPage />} />
        <Route path="/overview" element={<OverviewPage />} />
        <Route path="/model" element={<ModelPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/documents/:pkg" element={<PackagePage />} />
        <Route path="/source" element={<SourcePage />} />
        <Route path="/issues" element={<IssuesPage />} />
        <Route path="/issues/:issueId" element={<IssuePage />} />
        {/* The team's own pages: the client's old link or typed address leads home, not to an empty page. */}
        <Route path="/tasks" element={team ? <TasksPage /> : <Navigate to="/" replace />} />
        <Route path="/gates/:stage" element={team ? <GatePage /> : <Navigate to="/" replace />} />
        <Route path="/tasks/:taskId" element={team ? <TaskPage /> : <Navigate to="/" replace />} />
        <Route path="/ai" element={team ? <AiDeskPage /> : <Navigate to="/" replace />} />
        <Route path="/ai/routines" element={team ? <AiRoutinesPage /> : <Navigate to="/" replace />} />
        <Route path="/notifications" element={team ? <NotificationsPage /> : <Navigate to="/" replace />} />
        <Route path="/team" element={team ? <TeamPage /> : <Navigate to="/" replace />} />
        <Route path="/help" element={team ? <HelpPage /> : <Navigate to="/" replace />} />
        <Route path="/standard" element={team ? <StandardPage /> : <Navigate to="/" replace />} />
        {/* Former addresses, kept for links and bookmarks. */}
        <Route path="/plan" element={<RedirectKeepingQuery to="/model" add={{ tab: "plan" }} />} />
        <Route path="/intake" element={<Navigate to="/source" replace />} />
        <Route path="/packages" element={<Navigate to="/documents" replace />} />
        <Route path="/rfc" element={<Navigate to="/issues" replace />} />
        <Route path="/status/:pkg/:version" element={<StatusPage />} />
        {/* Unknown or old addresses (e.g. /login after signing in) lead home, not to a blank page. */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </AskContext.Provider>
      <AssistantSheet
        open={asking}
        onClose={() => setAsking(false)}
        onJobQueued={() => void qc.invalidateQueries({ queryKey: ["jobs"] })}
        onDataChanged={refreshData}
      />
    </WorkspaceLayout>
  );
}

/** Redirect that keeps the query string (e.g. `?issue=`) and adds to it. */
function RedirectKeepingQuery({ to, add }: { to: string; add: Record<string, string> }) {
  const location = useLocation();
  const params = new URLSearchParams(location.search);
  for (const [key, value] of Object.entries(add)) params.set(key, value);
  return <Navigate to={`${to}?${params.toString()}`} replace />;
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
