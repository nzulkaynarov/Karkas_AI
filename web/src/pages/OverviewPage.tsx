import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, PenLine } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ActivityFeed } from "@/components/ActivityFeed";
import { describeLocation, formatWhen, isActiveIssue } from "@/components/issues";
import { PageHeader } from "@/components/layout";
import { VERIFIED_STATUSES } from "@/components/PlanView";
import {
  AI_NAME,
  Badge,
  Button,
  Checkbox,
  Dialog,
  Field,
  KeyFigure,
  Notice,
  OriginMark,
  Panel,
  Person,
  StageBar,
  Textarea,
  YourTurn,
  formatUsd,
} from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import type { AiDesk, ObjectStage, StageGate } from "@/types/api";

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
        title={passport?.object_name || "Объект"}
        sub={[passport?.project_code, passport?.location].filter(Boolean).join(" · ")}
        actions={stage?.can_change && stage.next ? <AdvanceButton stage={stage} /> : undefined}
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
                  ? `${budget.packages_total} пакета · с резервом ${budget.contingency_pct} %`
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

const GATE_BADGE: Record<StageGate["state"], { tone: "ok" | "attention"; text: string }> = {
  ok: { tone: "ok", text: "Выполнено" },
  wait: { tone: "attention", text: "Не выполнено" },
  sign: { tone: "attention", text: "Нужна подпись инженера" },
};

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
      {stage.gates.length === 0 ? (
        <p className="text-body-sm text-ink-2">У стадии нет условий перехода.</p>
      ) : (
        <ul className="-my-3" aria-label="Условия перехода">
          {stage.gates.map((g) => (
            <li
              key={g.key}
              data-state={g.state}
              className="flex flex-wrap items-start gap-3 border-b border-line py-3 last:border-b-0"
            >
              <div className="min-w-0 flex-1 basis-80">
                <div className="text-label text-ink">{g.title}</div>
                {g.detail && <div className="text-body-sm text-ink-2">{g.detail}</div>}
                {g.links.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
                    {g.links.map((l) => (
                      <Link key={l.to + l.label} to={l.to} className="text-body-sm text-brand hover:underline">
                        {l.label}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
              <Badge
                variant={GATE_BADGE[g.state].tone}
                icon={g.state === "sign" ? PenLine : undefined}
              >
                {GATE_BADGE[g.state].text}
              </Badge>
            </li>
          ))}
        </ul>
      )}
      <Notice
        tone={stage.can_advance ? "ok" : "info"}
        title={
          stage.can_advance
            ? "Все условия выполнены: переход открыт"
            : "Кнопка перехода откроется, когда все условия выполнены"
        }
      >
        Условия задаёт шаблон объекта и проверяет расчёт.
        {now && now.signers.length > 0 && (
          <> Итог стадии подписывают: {now.signers.join(", ").toLowerCase()}. Фирма сама себя не утверждает.</>
        )}{" "}
        Пока подпись снаружи не вносится в портал, следующую стадию открывает тот, кто ведёт объект.
      </Notice>
    </Panel>
  );
}

function AdvanceButton({ stage }: { stage: ObjectStage }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const [note, setNote] = useState("");
  const advanceM = useMutation({
    mutationFn: () => api.advanceStage(stage.next!, note),
    onSuccess: (next) => {
      qc.setQueryData(["object-stage"], next);
      void qc.invalidateQueries({ queryKey: ["ai-desk"] });
      void qc.invalidateQueries({ queryKey: ["task-board"] });
      setOpen(false);
      setNote("");
      setSure(false);
    },
  });
  return (
    <>
      <Button disabled={!stage.can_advance} onClick={() => setOpen(true)}>
        {!stage.can_advance && <Lock aria-hidden="true" />}
        Перейти к стадии «{stage.next_name}»
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={`Перейти к стадии «${stage.next_name}»?`}
        description="Все условия выполнены. Переход запишется в истории объекта с тем, кто его сделал."
      >
        <div className="flex flex-col gap-4">
          <Field label="Комментарий (не обязательно)" htmlFor="stage-note">
            <Textarea id="stage-note" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
            <Checkbox checked={sure} onCheckedChange={(v) => setSure(v === true)} />
            <span>Я проверил условия и перевожу объект на стадию «{stage.next_name}»</span>
          </label>
          {advanceM.isError && (
            <Notice tone="danger" title="Переход не выполнен">
              {advanceM.error.message}
            </Notice>
          )}
          <div className="flex flex-wrap justify-end gap-3">
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Отмена
            </Button>
            <Button disabled={!sure} loading={advanceM.isPending} onClick={() => advanceM.mutate()}>
              Перейти
            </Button>
          </div>
        </div>
      </Dialog>
    </>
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
                    : "Сводки ещё нет. Поручите её — ответ придёт заданием на утверждение."}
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
        <p className="text-body-sm text-ink-2">Результатов на утверждение нет.</p>
      )}
      {askM.isError && (
        <Notice tone="danger" title="Поручение не отправлено">
          {askM.error.message}
        </Notice>
      )}
    </Panel>
  );
}
