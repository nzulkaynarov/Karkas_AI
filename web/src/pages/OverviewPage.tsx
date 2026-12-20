import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { ActivityFeed } from "@/components/ActivityFeed";
import { describeLocation, formatWhen, isActiveIssue } from "@/components/issues";
import { PageHeader } from "@/components/layout";
import { Badge, Button, KeyFigure, Panel, YourTurn, formatUsd } from "@/components/ui";
import { api } from "@/lib/api";
import { VERIFIED_STATUSES } from "@/components/PlanView";

const MAX_MINE = 5;

/** «Обзор»: the object at a glance — what waits for you, what changed, the key figures. */
export function OverviewPage() {
  const passportQ = useQuery({ queryKey: ["passport"], queryFn: api.getPassport });
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const activityQ = useQuery({ queryKey: ["activity"], queryFn: api.listActivity });
  const budgetQ = useQuery({ queryKey: ["budget"], queryFn: api.getBudget });
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const geometryQ = useQuery({ queryKey: ["geometry"], queryFn: api.getGeometry });

  const passport = passportQ.data;
  const mine = (issuesQ.data ?? []).filter((i) => isActiveIssue(i) && i.ball_is_mine);
  const openings = sectionQ.data?.opening_records ?? [];
  const verified = openings.filter((r) => VERIFIED_STATUSES.has(r.status)).length;
  const budget = budgetQ.data;
  const stale = geometryQ.data?.stale_artifacts ?? [];

  return (
    <>
      <PageHeader
        title={passport?.object_name || "Объект"}
        sub={[passport?.project_code, passport?.location].filter(Boolean).join(" · ")}
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
        <div className="flex min-w-0 flex-col gap-6">
          <Panel
            title="Ждёт вас"
            meta={mine.length > 0 ? <Badge variant="attention">{mine.length}</Badge> : null}
          >
            {issuesQ.isPending ? (
              <p className="text-body-sm text-ink-3">Загрузка…</p>
            ) : mine.length === 0 ? (
              <p className="text-body-sm text-ink-2">Сейчас ничего не ждёт вашего хода.</p>
            ) : (
              <ul className="-my-3">
                {mine.slice(0, MAX_MINE).map((issue) => (
                  <li
                    key={issue.id}
                    className="flex flex-wrap items-center gap-3 border-b border-line py-3 last:border-b-0"
                  >
                    <div className="min-w-0 flex-1 basis-80">
                      <YourTurn />
                      <div className="mt-1 text-label text-ink">
                        Замечание {issue.number}: {issue.title}
                      </div>
                      <div className="text-body-sm text-ink-2">
                        {describeLocation(issue.location)} · {issue.author_name} ·{" "}
                        {formatWhen(issue.updated_at)}
                      </div>
                    </div>
                    <Button asChild variant="secondary" size="sm">
                      <Link to={`/issues/${issue.id}`}>Открыть</Link>
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            {mine.length > MAX_MINE && (
              <Link to="/issues" className="text-body-sm text-brand underline">
                Все замечания, где ваш ход ({mine.length})
              </Link>
            )}
          </Panel>

          <section aria-label="Что изменилось" className="flex flex-col gap-3">
            <h2 className="text-h2 text-ink">Что изменилось</h2>
            <ActivityFeed items={activityQ.data} loading={activityQ.isPending} />
          </section>
        </div>

        <div className="flex min-w-0 flex-col gap-6">
          <Panel title="Цифры">
            <KeyFigure
              label="Смета затрат"
              value={budget ? formatUsd(budget.grand_total_usd) : "—"}
              hint={
                budget
                  ? `${budget.packages_total} пакета · с резервом ${budget.contingency_pct} %`
                  : undefined
              }
            />
            <KeyFigure
              label="Пакетов собрано полностью"
              value={budget ? `${budget.packages_complete} из ${budget.packages_total}` : "—"}
              hint={
                <Link to="/documents" className="text-brand underline">
                  Документы
                </Link>
              }
            />
            <KeyFigure
              label="Проёмов с проверенными размерами"
              value={openings.length ? `${verified} из ${openings.length}` : "—"}
              hint={
                <Link to="/source?tab=measurements" className="text-brand underline">
                  Обмеры
                </Link>
              }
            />
          </Panel>

          <Panel title="Модель">
            {stale.length > 0 ? (
              <Badge variant="attention">Устарело: {stale.join(", ")}</Badge>
            ) : (
              <Badge variant="ok">Виды и превью собраны из текущей модели</Badge>
            )}
            <Button asChild variant="secondary" size="sm">
              <Link to="/model">Открыть модель</Link>
            </Button>
          </Panel>
        </div>
      </div>
    </>
  );
}
