import { useQuery } from "@tanstack/react-query";
import { Box, Camera, Mic, Plus } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import {
  ISSUE_STATUS_LABEL,
  NewIssueSheet,
  describeLocation,
  formatWhen,
  isActiveIssue,
} from "@/components/issues";
import { ActivityFeed } from "@/components/ActivityFeed";
import { MyWork } from "@/components/MyWork";
import { Button, Card, OriginMark, cn } from "@/components/ui";
import { api } from "@/lib/api";
import { shortObjectName } from "@/lib/glossary";
import { useAsk } from "@/lib/ask";
import { hasRole, useAuth } from "@/lib/auth";
import { useIsPhone } from "@/lib/useIsPhone";
import type { IssueSummary, RoomPlanPuzzleReport, StageAwaiting, TaskSummary } from "@/types/api";

/** iPhone LiDAR accuracy stated on every scan report (±20 mm); larger deltas are real. */
const SCAN_TOLERANCE_MM = 20;
/** Opening record statuses that already carry verified dimensions (as on the model page). */
const VERIFIED_STATUSES = new Set(["замер", "решение"]);
const MAX_WAITING = 6;

interface TodayItem {
  key: string;
  label: string;
  title: string;
  meta: string;
  action: string;
  to: string;
  tone: "proposal" | "issue" | "scan" | "survey" | "task" | "sign";
}

function taskItem(task: TaskSummary): TodayItem {
  return {
    key: `task-${task.id}`,
    label: `Задание · ${task.state_label}`,
    title: task.title,
    meta: [task.domain_label, task.due_date && `срок ${formatWhen(task.due_date)}`].filter(Boolean).join(" · "),
    action: "Открыть",
    to: `/tasks/${task.id}`,
    tone: "task",
  };
}

function signItem(item: StageAwaiting): TodayItem {
  return {
    key: `sign-${item.stage}-${item.version}-${item.signer}`,
    label: item.own
      ? "Ждёт вашей подписи"
      : `${item.member_name ? "Внести решение" : "Решить за сторону"}: ${item.signer_label.toLowerCase()}`,
    title: `Итог стадии «${item.stage_name}», пакет v${item.version}`,
    meta: item.own
      ? `Ворота ${item.number}`
      : item.member_name
        ? `${item.member_name} не работает в портале`
        : "Человека за стороной нет",
    action: "Открыть пакет",
    to: item.link,
    tone: "sign",
  };
}

function scanMismatches(scan: RoomPlanPuzzleReport): number {
  return scan.matches.filter((m) =>
    [m.delta_width_mm, m.delta_height_mm, m.delta_sill_mm].some(
      (d) => d != null && Math.abs(d) > SCAN_TOLERANCE_MM,
    ),
  ).length;
}

function issueItem(issue: IssueSummary): TodayItem {
  const proposal = issue.status === "proposed";
  return {
    key: `issue-${issue.id}`,
    label: proposal ? `Предложение на решении · ${issue.number}` : `Замечание · ${issue.number}`,
    title: issue.title,
    meta: `${describeLocation(issue.location)} · от: ${issue.author_name}`,
    action: proposal ? "Посмотреть и решить" : "Ответить",
    to: `/issues/${issue.id}`,
    tone: proposal ? "proposal" : "issue",
  };
}

function scanItem(scan: RoomPlanPuzzleReport): TodayItem {
  const diff = scanMismatches(scan);
  const room = scan.room_num != null ? `пом. ${scan.room_num}` : "несколько помещений";
  return {
    key: `scan-${scan.scan_id}`,
    label: "Новый обмер",
    title:
      diff > 0
        ? `Скан загружен: размеров расходится с моделью — ${diff}`
        : "Скан загружен: расхождений больше ±20 мм нет",
    meta: `${room} · ${formatWhen(scan.created_at)}`,
    action: "Сравнить",
    to: `/source?tab=measurements&scan=${scan.scan_id}`,
    tone: "scan",
  };
}

const TONE_LABEL: Record<TodayItem["tone"], string> = {
  proposal: "text-brand",
  issue: "text-attention-ink",
  scan: "text-ok-ink",
  survey: "text-ink-2",
  task: "text-brand",
  sign: "text-attention-ink",
};

export function TodayPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const canWrite = hasRole(user, "foreman");
  const isGip = hasRole(user, "gip");
  // An outside reviewer: reads the object, signs, writes issues; not the team's routine.
  const reviewer = user?.access === "reviewer";
  const phone = useIsPhone();

  const passportQ = useQuery({ queryKey: ["passport"], queryFn: api.getPassport });
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const scansQ = useQuery({ queryKey: ["lidar-scans"], queryFn: api.listLidarScans, enabled: canWrite });
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection, enabled: canWrite });
  const activityQ = useQuery({ queryKey: ["activity"], queryFn: api.listActivity });
  // Assignments and the ИИ-ГИП are the team's: the client sees neither.
  const tasksQ = useQuery({ queryKey: ["tasks"], queryFn: () => api.listTasks(), enabled: canWrite });
  const routinesQ = useQuery({ queryKey: ["ai-routines"], queryFn: api.aiRoutines, enabled: canWrite && !reviewer });
  const signQ = useQuery({ queryKey: ["awaiting-signature"], queryFn: api.awaitingSignature, enabled: canWrite });
  const ask = useAsk();

  const active = (issuesQ.data ?? []).filter(isActiveIssue);
  const pendingScans = (scansQ.data ?? []).filter((scan) => !scan.demo && !scan.applied_at && !scan.dismissed_at);
  const unmeasured = (sectionQ.data?.opening_records ?? [])
    .filter((rec) => !VERIFIED_STATUSES.has(rec.status))
    .map((rec) => rec.mark);

  const mine: TodayItem[] = [
    ...(signQ.data ?? []).map(signItem),
    ...(tasksQ.data ?? []).filter((t) => t.my_turn).map(taskItem),
    ...active.filter((i) => i.ball_is_mine).map(issueItem),
  ];
  if (isGip) mine.push(...pendingScans.map(scanItem));
  if (canWrite && !reviewer && unmeasured.length > 0) {
    const shown = unmeasured.slice(0, 8).join(", ");
    const rest = unmeasured.length > 8 ? ` и ещё ${unmeasured.length - 8}` : "";
    mine.push({
      key: "survey",
      label: "Размеры без замера",
      title: `${shown}${rest} — размеры предварительные`,
      meta: "Нужен замер рулеткой или сканером",
      action: "Показать на плане",
      to: "/model?tab=plan",
      tone: "survey",
    });
  }

  const waitingIssues = active.filter(
    (i) => !i.ball_is_mine && (canWrite || i.author_name === user?.name),
  );
  const waitingScans = isGip || !canWrite ? [] : pendingScans;
  const waitingCount = waitingIssues.length + waitingScans.length;

  const loading = issuesQ.isPending || (canWrite && tasksQ.isPending);
  const digest = routinesQ.data?.digest;
  const project = passportQ.data
    ? [shortObjectName(passportQ.data.object_name), passportQ.data.project_code].filter(Boolean).join(" · ")
    : "";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          {project && <p className="text-body-sm text-ink-2">{project}</p>}
          <h1 className="text-h1 font-bold text-ink">Мои дела</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to={phone ? "/model?tab=plan" : "/model"}
            className="inline-flex min-h-control items-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-body-sm font-semibold text-ink hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          >
            <Box className="size-4" /> {phone ? "Открыть план" : "Открыть модель"}
          </Link>
          {canWrite && !phone && (
            <Button className="min-h-control" onClick={() => setCreating(true)}>
              <Plus className="size-4" /> Новое замечание
            </Button>
          )}
        </div>
      </div>

      {issuesQ.isError && (
        <p role="alert" className="rounded-md bg-danger-tint p-3 text-body-sm text-danger-ink">
          Не удалось загрузить замечания: {issuesQ.error.message}
        </p>
      )}

      {/* The person's own work on the object comes first: their part, decisions, purchase. */}
      {canWrite && !reviewer && <MyWork />}

      <div className="flex flex-wrap items-start gap-6">
        <div className="min-w-0 grow-999 shrink basis-140 space-y-6">
          {canWrite && !reviewer && (
            <Card className="flex flex-col gap-3 p-4">
              <div>
                <OriginMark kind="ai">Сводка ИИ-ГИП</OriginMark>
              </div>
              <p className="text-body-sm whitespace-pre-line text-ink">
                {digest?.text || "Сводка дня появится вечером: ИИ-ГИП пишет её по событиям объекта."}
              </p>
              <Button variant="secondary" className="w-full min-h-control md:w-auto md:self-start" onClick={ask}>
                <Mic className="size-4" /> Сказать или написать ИИ-ГИП
              </Button>
            </Card>
          )}
          <Section title="Ждёт вас" count={loading ? null : mine.length}>
            {!loading && mine.length === 0 ? (
              <EmptyNote>Сейчас ничего не ждёт вашего хода.</EmptyNote>
            ) : (
              <ul className="space-y-2">
                {mine.map((item) => (
                  <ActionRow key={item.key} item={item} />
                ))}
              </ul>
            )}
          </Section>

          <Section title="Вы ждёте других" count={loading ? null : waitingCount}>
            {!loading && waitingCount === 0 ? (
              <EmptyNote>Никого не ждёте.</EmptyNote>
            ) : (
              <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
                {waitingIssues.slice(0, MAX_WAITING).map((issue) => (
                  <WaitingRow
                    key={issue.id}
                    to={`/issues/${issue.id}`}
                    title={`${issue.number} ${issue.title}`}
                    sub={ISSUE_STATUS_LABEL[issue.status]}
                    who={issue.ball?.label ?? "—"}
                  />
                ))}
                {waitingScans.map((scan) => (
                  <WaitingRow
                    key={scan.scan_id}
                    to={`/source?tab=measurements&scan=${scan.scan_id}`}
                    title="Загруженный скан ждёт решения"
                    sub={scan.room_num != null ? `пом. ${scan.room_num}` : "несколько помещений"}
                    who="ГИП"
                  />
                ))}
              </ul>
            )}
            {waitingIssues.length > MAX_WAITING && (
              <Link to="/issues" className="inline-block min-h-control py-3 text-body-sm font-semibold underline">
                Все замечания ({waitingIssues.length})
              </Link>
            )}
          </Section>
        </div>

        <aside className="min-w-0 flex-1 basis-80">
          <Section title="Что изменилось">
            <ActivityFeed items={activityQ.data} loading={activityQ.isPending} />
          </Section>
        </aside>
      </div>

      {canWrite && phone && (
        <>
          {/* Room for the pinned button above the bottom bar. */}
          <div className="h-20" aria-hidden="true" />
          <div className="fixed inset-x-0 bottom-14 z-20 border-t border-line bg-surface px-4 py-3">
            <Button className="w-full min-h-12" onClick={() => setCreating(true)}>
              <Camera className="size-4" /> Новое замечание с объекта
            </Button>
          </div>
        </>
      )}

      <NewIssueSheet
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(issue) => navigate(`/issues/${issue.id}`)}
      />
    </div>
  );
}

function Section({ title, count, children }: { title: string; count?: number | null; children: ReactNode }) {
  return (
    <section className="space-y-3" aria-label={title}>
      <h2 className="flex items-center gap-2 text-h2 font-bold text-ink">
        {title}
        {count != null && (
          <span className="rounded-full bg-line px-3 py-1 text-body-sm font-semibold text-ink">
            {count}
          </span>
        )}
      </h2>
      {children}
    </section>
  );
}

function EmptyNote({ children }: { children: ReactNode }) {
  return <Card className="p-6 text-body-sm text-ink-2">{children}</Card>;
}

function ActionRow({ item }: { item: TodayItem }) {
  return (
    <li>
      <Card className="flex flex-wrap items-center gap-x-4 gap-y-3 p-4">
        <div className="min-w-0 flex-1 basis-80 space-y-1">
          <p className={cn("text-caption font-bold", TONE_LABEL[item.tone])}>{item.label}</p>
          <p className="font-semibold text-ink">{item.title}</p>
          <p className="text-body-sm text-ink-2">{item.meta}</p>
        </div>
        <Link
          to={item.to}
          className={cn(
            "inline-flex min-h-control items-center rounded-md px-4 text-body-sm font-semibold",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-1",
            item.tone === "proposal"
              ? "bg-brand text-on-brand hover:bg-brand"
              : "border border-line-strong bg-surface text-ink hover:bg-sunken",
          )}
        >
          {item.action}
        </Link>
      </Card>
    </li>
  );
}

function WaitingRow({ to, title, sub, who }: { to: string; title: string; sub: string; who: string }) {
  return (
    <li>
      <Link
        to={to}
        className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand"
      >
        <span className="min-w-0">
          <span className="block font-medium text-ink">{title}</span>
          <span className="block text-body-sm text-ink-2">{sub}</span>
        </span>
        <span className="text-body-sm text-ink-2">Ход: {who}</span>
      </Link>
    </li>
  );
}
