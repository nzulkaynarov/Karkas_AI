import { useQuery } from "@tanstack/react-query";
import { Paperclip, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import {
  ISSUE_STATUS_LABEL,
  ISSUE_STATUS_STYLE,
  NewIssueSheet,
  describeLocation,
  formatWhen,
  isActiveIssue,
} from "@/components/issues";
import { Button, Card, cn } from "@/components/ui";
import { api } from "@/lib/api";
import type { IssueSummary } from "@/types/api";

type Filter = "active" | "mine" | "closed";

export function IssuesPage() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<Filter>("active");
  const [creating, setCreating] = useState(false);
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });

  const all = issuesQ.data ?? [];
  const counts = useMemo(
    () => ({
      active: all.filter(isActiveIssue).length,
      mine: all.filter((i) => isActiveIssue(i) && i.ball_is_mine).length,
      closed: all.filter((i) => !isActiveIssue(i)).length,
    }),
    [all],
  );
  const shown = all.filter((issue) =>
    filter === "active"
      ? isActiveIssue(issue)
      : filter === "mine"
        ? isActiveIssue(issue) && issue.ball_is_mine
        : !isActiveIssue(issue),
  );

  const filters: { key: Filter; label: string }[] = [
    { key: "active", label: `Открытые · ${counts.active}` },
    { key: "mine", label: `Мой ход · ${counts.mine}` },
    { key: "closed", label: `Закрытые · ${counts.closed}` },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-stone-900">Замечания</h1>
          <p className="text-sm text-stone-600">
            Всё, что нужно решить по объекту: с местом, фото, перепиской и тем, чей сейчас ход.
          </p>
        </div>
        <Button onClick={() => setCreating(true)} className="min-h-[44px]">
          <Plus className="size-4" />
          Новое замечание
        </Button>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Фильтр замечаний">
        {filters.map((f) => (
          <button
            key={f.key}
            type="button"
            role="tab"
            aria-selected={filter === f.key}
            onClick={() => setFilter(f.key)}
            className={cn(
              "min-h-[44px] rounded-full px-4 text-sm font-medium",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-1",
              filter === f.key
                ? "bg-slate-900 text-white"
                : "border border-stone-300 bg-white text-stone-800 hover:bg-stone-100",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      {issuesQ.isError && (
        <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">
          Не удалось загрузить замечания: {issuesQ.error.message}
        </p>
      )}

      {issuesQ.isSuccess && shown.length === 0 && (
        <Card className="p-8 text-center text-sm text-stone-600">
          {filter === "mine"
            ? "Сейчас ничего не ждёт вашего хода."
            : filter === "closed"
              ? "Закрытых замечаний пока нет."
              : "Открытых замечаний нет. Новое можно поставить здесь или прямо на плане."}
        </Card>
      )}

      {shown.length > 0 && (
        <ul className="space-y-2">
          {shown.map((issue) => (
            <IssueRow key={issue.id} issue={issue} />
          ))}
        </ul>
      )}

      <NewIssueSheet
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(issue) => navigate(`/issues/${issue.id}`)}
      />
    </div>
  );
}

function IssueRow({ issue }: { issue: IssueSummary }) {
  return (
    <li>
      <Link
        to={`/issues/${issue.id}`}
        className={cn(
          "flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl border bg-white px-4 py-3",
          "hover:border-stone-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900",
          issue.ball_is_mine && isActiveIssue(issue) ? "border-blue-300 bg-blue-50" : "border-stone-200",
        )}
      >
        <span className="w-10 shrink-0 text-sm font-bold text-stone-500">{issue.number}</span>
        <span className="min-w-0 flex-[1_1_320px]">
          <span className="block font-semibold text-stone-900">{issue.title}</span>
          <span className="block text-sm text-stone-600">
            {describeLocation(issue.location)}
            {issue.comment_count > 0 && ` · сообщений: ${issue.comment_count}`}
            {issue.attachment_count > 0 && (
              <span className="ml-1 inline-flex items-center gap-0.5">
                · <Paperclip className="size-3.5" aria-hidden="true" /> {issue.attachment_count}
              </span>
            )}
          </span>
        </span>
        <span className={cn("text-sm font-semibold", ISSUE_STATUS_STYLE[issue.status])}>
          {ISSUE_STATUS_LABEL[issue.status]}
        </span>
        <span className="w-36 text-sm text-stone-700">
          {isActiveIssue(issue) && issue.ball
            ? issue.ball_is_mine
              ? <strong>Ход: вы</strong>
              : `Ход: ${issue.ball.label}`
            : ""}
        </span>
        <span className="w-14 text-right text-sm text-stone-500">{formatWhen(issue.updated_at)}</span>
      </Link>
    </li>
  );
}
