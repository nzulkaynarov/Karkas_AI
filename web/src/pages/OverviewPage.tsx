import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Send } from "lucide-react";
import { Link } from "react-router-dom";

import { ActivityFeed } from "@/components/ActivityFeed";
import { GateList } from "@/components/gates";
import { describeLocation, formatWhen, isActiveIssue } from "@/components/issues";
import { PageHeader } from "@/components/layout";
import { VERIFIED_STATUSES } from "@/components/PlanView";
import { ShownProject } from "@/components/ShownProject";
import {
  AI_NAME,
  Badge,
  Button,
  KeyFigure,
  Notice,
  OriginMark,
  Panel,
  Person,
  StageBar,
  YourTurn,
  formatUsd,
} from "@/components/ui";
import { accuracyText } from "@/components/Accuracy";
import { api } from "@/lib/api";
import { shortObjectName } from "@/lib/glossary";
import { hasRole, useAuth } from "@/lib/auth";
import type { AiDesk, ObjectStage } from "@/types/api";

const MAX_MINE = 5;
const MAX_PEOPLE = 6;
const DAY_SUMMARY = "day_summary";

/** «Обзор»: the stage and what it takes to move on, what the ИИ-ГИП prepared, what waits. */
export function OverviewPage() {
  const { user } = useAuth();
  const team = hasRole(user, "foreman");
  const passportQ = useQuery({ queryKey: ["passport"], queryFn: api.getPassport });
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const activityQ = useQuery({ queryKey: ["activity"], queryFn: api.listActivity });
  const budgetQ = useQuery({ queryKey: ["budget"], queryFn: api.getBudget });
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const geometryQ = useQuery({ queryKey: ["geometry"], queryFn: api.getGeometry });
  const stageQ = useQuery({ queryKey: ["object-stage"], queryFn: api.getObjectStage, enabled: team });
  const deskQ = useQuery({ queryKey: ["ai-desk"], queryFn: api.getAiDesk, enabled: team });
  const teamQ = useQuery({ queryKey: ["team"], queryFn: api.getTeam, enabled: team });
  const people = (teamQ.data?.members ?? []).filter((m) => m.active);

  const passport = passportQ.data;
  const stage = stageQ.data;
  const mine = (issuesQ.data ?? []).filter((i) => isActiveIssue(i) && i.ball_is_mine);
  const openings = sectionQ.data?.opening_records ?? [];
  const verified = openings.filter((r) => VERIFIED_STATUSES.has(r.status)).length;
  const budget = budgetQ.data;
  const stale = geometryQ.data?.stale_artifacts ?? [];

  return (
    <>
      <PageHeader
        title={(passport && shortObjectName(passport.object_name)) || "Объект"}
        sub={[passport?.project_code, passport?.location].filter(Boolean).join(" · ")}
        actions={stage?.can_change && stage.next ? <SendButton stage={stage} /> : undefined}
      />
      {stage && (
        <div className="mb-6 rounded-lg border border-line bg-surface p-5">
          <StageBar
            current={stage.stages.findIndex((s) => s.state === "current")}
            names={stage.stages.map((s) => s.name)}
            start={0}
          />
        </div>
      )}
      {!team && <ShownProject />}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
        <div className="flex min-w-0 flex-col gap-6">
          {team && <AiPrepared desk={deskQ.data} />}
          {stage && <GatesPanel stage={stage} />}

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
                  ? `${accuracyText(budget)} · с резервом ${budget.contingency_pct} %`
                  : undefined
              }
            />
            <KeyFigure
              label="Срок по графику"
              value="—"
              hint="график работ появится перед стройкой"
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

          {people.length > 0 && (
            <Panel title="Команда">
              {people.slice(0, MAX_PEOPLE).map((m) => (
                <Person
                  key={m.party}
                  name={m.name}
                  role={[m.works_as, m.section_names.join(", ")].filter(Boolean).join(" · ")}
                />
              ))}
              <Button asChild variant="quiet" size="sm">
                <Link to="/team">Вся команда · {people.length}</Link>
              </Button>
            </Panel>
          )}

          {stage && stage.history.length > 0 && (
            <Panel title="Переходы стадий">
              <ul className="flex flex-col gap-2 text-body-sm">
                {stage.history.slice(0, 5).map((h) => (
                  <li key={h.at}>
                    <span className="text-label text-ink">«{h.stage_name}»</span>{" "}
                    <span className="text-ink-2">
                      · {h.by_name} · {formatWhen(h.at)}
                      {h.note && ` · ${h.note}`}
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}

function GatesPanel({ stage }: { stage: ObjectStage }) {
  if (!stage.next) {
    return (
      <Panel title={`Стадия «${stage.current_name}»`}>
        <p className="text-body-sm text-ink-2">Это последняя стадия объекта.</p>
      </Panel>
    );
  }
  const now = stage.stages.find((s) => s.key === stage.current);
  return (
    <Panel
      title={`Ворота ${now?.number ?? ""}: чтобы закрыть стадию «${stage.current_name}»`}
      meta={<OriginMark kind="code">Проверяет расчёт</OriginMark>}
    >
      {now?.outcome && <p className="text-body-sm text-ink-2">{now.outcome}</p>}
      <GateList gates={stage.gates} />
      <Notice
        tone={stage.can_send ? "ok" : "info"}
        title={
          stage.can_send
            ? "Условия выполнены: пакет можно отправить на подпись"
            : "Пакет уйдёт на подпись, когда все условия выполнены"
        }
        action={
          <Button asChild variant="quiet" size="sm">
            <Link to={`/gates/${stage.current}`}>Открыть ворота</Link>
          </Button>
        }
      >
        Условия задаёт шаблон объекта и проверяет расчёт.
        {now && now.signers.length > 0 && (
          <> Итог стадии подписывают: {now.signers.join(", ").toLowerCase()}.</>
        )}
      </Notice>
    </Panel>
  );
}

/** «Отправить пакет на подпись»: closed until every other gate holds; the sending is on the gate page. */
function SendButton({ stage }: { stage: ObjectStage }) {
  if (!stage.can_send) {
    return (
      <Button disabled>
        <Lock aria-hidden="true" />
        Отправить пакет на подпись
      </Button>
    );
  }
  return (
    <Button asChild>
      <Link to={`/gates/${stage.current}`}>
        <Send aria-hidden="true" />
        Отправить пакет на подпись
      </Link>
    </Button>
  );
}

/** «ИИ-ГИП подготовил»: results waiting for a decision and today's summary. */
function AiPrepared({ desk }: { desk: AiDesk | undefined }) {
  const qc = useQueryClient();
  const summaryTitle = desk?.quick.find((q) => q.key === DAY_SUMMARY)?.title;
  const summary = summaryTitle
    ? [...(desk?.waiting ?? []), ...(desk?.done ?? [])].find((d) => d.title === summaryTitle && d.excerpt)
    : undefined;
  const pending = summaryTitle ? desk?.working.find((d) => d.title === summaryTitle) : undefined;
  const waiting = (desk?.waiting ?? []).filter((d) => d !== summary).slice(0, 3);
  const askM = useMutation({
    mutationFn: () => api.instructAi({ key: DAY_SUMMARY }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["ai-desk"] }),
  });

  return (
    <Panel
      title={`${AI_NAME} подготовил`}
      action={
        <Button asChild variant="quiet" size="sm">
          <Link to="/ai">Все поручения</Link>
        </Button>
      }
    >
      {!desk ? (
        <p className="text-body-sm text-ink-3">Загрузка…</p>
      ) : (
        <ul className="-my-3">
          {waiting.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-3 border-b border-line py-3">
              <div className="min-w-0 flex-1 basis-80">
                <div className="flex flex-wrap items-center gap-2">
                  {d.my_turn && <YourTurn />}
                  <OriginMark kind="ai" />
                </div>
                <div className="mt-1 text-label text-ink">{d.title}</div>
                {d.excerpt && <div className="line-clamp-2 text-body-sm text-ink-2">{d.excerpt}</div>}
              </div>
              <Button asChild variant="secondary" size="sm">
                <Link to={`/tasks/${d.id}`}>Проверить</Link>
              </Button>
            </li>
          ))}
          <li className="flex flex-wrap items-center gap-3 py-3">
            <div className="min-w-0 flex-1 basis-80">
              <OriginMark kind="ai">Сводка {AI_NAME}</OriginMark>
              <p className="mt-1 line-clamp-4 whitespace-pre-line text-body-sm text-ink">
                {summary
                  ? summary.excerpt
                  : pending
                    ? `${AI_NAME} готовит сводку…`
                    : "Сводки ещё нет. Поручите её — ответ придёт заданием."}
              </p>
            </div>
            {summary ? (
              <Button asChild variant="quiet" size="sm">
                <Link to={`/tasks/${summary.id}`}>Открыть</Link>
              </Button>
            ) : (
              summaryTitle &&
              !pending && (
                <Button variant="secondary" size="sm" loading={askM.isPending} onClick={() => askM.mutate()}>
                  Подготовить сводку
                </Button>
              )
            )}
          </li>
        </ul>
      )}
      {waiting.length === 0 && desk && desk.waiting.length === 0 && (
        <p className="text-body-sm text-ink-2">Результатов на допуск нет.</p>
      )}
      {askM.isError && (
        <Notice tone="danger" title="Поручение не отправлено">
          {askM.error.message}
        </Notice>
      )}
    </Panel>
  );
}
