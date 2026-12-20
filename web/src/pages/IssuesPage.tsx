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
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-h1 font-bold text-ink">Замечания</h1>
          <p className="text-body-sm text-ink-2">
            Всё, что нужно решить по объекту: с местом, фото, перепиской и тем, чей сейчас ход.
          </p>
        </div>
        <Button onClick={() => setCreating(true)} className="min-h-control">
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
              "min-h-control rounded-full px-4 text-body-sm font-medium",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-1",
              filter === f.key
                ? "bg-brand text-on-brand"
                : "border border-line-strong bg-surface text-ink hover:bg-sunken",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      {issuesQ.isError && (
        <p role="alert" className="rounded-md bg-danger-tint p-3 text-body-sm text-danger-ink">
          Не удалось загрузить замечания: {issuesQ.error.message}
        </p>
      )}

      {issuesQ.isSuccess && shown.length === 0 && (
        <Card className="p-8 text-center text-body-sm text-ink-2">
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
          "flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border bg-surface px-4 py-3",
          "hover:border-line-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
          issue.ball_is_mine && isActiveIssue(issue) ? "border-brand-tint bg-brand-tint" : "border-line",
        )}
      >
        <span className="w-10 shrink-0 text-body-sm font-bold text-ink-3">{issue.number}</span>
        <span className="min-w-0 flex-1 basis-80">
          <span className="block font-semibold text-ink">{issue.title}</span>
          <span className="block text-body-sm text-ink-2">
            {describeLocation(issue.location)}
            {issue.comment_count > 0 && ` · сообщений: ${issue.comment_count}`}
            {issue.attachment_count > 0 && (
              <span className="ml-1 inline-flex items-center gap-1">
                · <Paperclip className="size-3.5" aria-hidden="true" /> {issue.attachment_count}
              </span>
            )}
          </span>
        </span>
        <span className={cn("text-body-sm font-semibold", ISSUE_STATUS_STYLE[issue.status])}>
          {ISSUE_STATUS_LABEL[issue.status]}
        </span>
        <span className="w-36 text-body-sm text-ink-2">
          {isActiveIssue(issue) && issue.ball
            ? issue.ball_is_mine
              ? <strong>Ход: вы</strong>
              : `Ход: ${issue.ball.label}`
            : ""}
        </span>
        <span className="w-14 text-right text-body-sm text-ink-3">{formatWhen(issue.updated_at)}</span>
      </Link>
    </li>
  );
}
