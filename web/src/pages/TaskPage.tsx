import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, PenLine, RotateCw, Send, Upload, UserPen } from "lucide-react";
import * as React from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { AtComputer } from "@/components/AtComputer";
import { ProxyEntrySheet, RECEIVED_VIA } from "@/components/ProxyEntry";
import { RoomViewsResult } from "@/components/RoomViews";

import { PageHeader } from "@/components/layout";
import { TaskStateMark } from "@/components/tasks";
import {
  AI_NAME,
  Badge,
  Button,
  Checkbox,
  Dialog,
  Field,
  FileRow,
  Input,
  Notice,
  Num,
  OriginMark,
  Panel,
  RuleRow,
  Select,
  StageBar,
  Textarea,
  formatBytes,
  formatDay,
  stepsOf,
  type RuleState,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useIsPhone } from "@/lib/useIsPhone";
import type { TaskDetail, TaskEvent, TaskResult } from "@/types/api";

/** One assignment on the «Запись» template: the steps on the left, admission, signature and facts on the right. */
export function TaskPage() {
  const { taskId } = useParams();
  const id = Number(taskId);
  const taskQ = useQuery({
    queryKey: ["task", id],
    queryFn: () => api.getTask(id),
    enabled: Number.isFinite(id),
    // While the ИИ-ГИП prepares a version, the page follows it.
    refetchInterval: (q) => (q.state.data?.ai_working ? 2000 : false),
  });
  const task = taskQ.data;
  // «Внести за участника» from the team page opens the panel at once.
  const [params, setParams] = useSearchParams();
  const entering = params.get("enter") === "1";
  const setEntering = (on: boolean) =>
    setParams((p) => {
      if (on) p.set("enter", "1");
      else p.delete("enter");
      return p;
    });
  const onDone = useTaskUpdate(id);

  if (taskQ.isError) {
    return (
      <Notice tone="danger" title="Задание не открылось">
        {taskQ.error.message}
      </Notice>
    );
  }
  if (!task) return <p className="text-body-sm text-ink-2">Загрузка…</p>;

  return (
    <>
      <nav aria-label="Путь" className="mb-2 text-body-sm text-ink-2">
        <Link to="/tasks" className="hover:underline">
          Задания
        </Link>{" "}
        / {task.title}
      </nav>
      <PageHeader
        title={task.title}
        sub={task.brief !== task.title ? task.brief : undefined}
        actions={
          <>
            {isAi(task) && <OriginMark kind="ai">Поручение {AI_NAME}</OriginMark>}
            <TaskStateMark task={task} />
            {task.due_date && <span className="text-body-sm text-ink-2">срок {formatDay(task.due_date)}</span>}
            {task.can_enter_for && (
              <Button variant="secondary" onClick={() => setEntering(true)}>
                <UserPen aria-hidden="true" />
                Внести за участника
              </Button>
            )}
          </>
        }
      />
      {task.can_enter_for && (
        <ProxyEntrySheet task={task} open={entering} onClose={() => setEntering(false)} onDone={onDone} />
      )}
      <div className="mb-6 rounded-lg border border-line bg-surface p-5">
        <StageBar current={task.step} names={stepsOf(task)} label="Шаги задания" />
      </div>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
        <div className="flex min-w-0 flex-col gap-6">
          <InputsPanel task={task} />
          <WorkPanel task={task} />
          <ResultPanel task={task} />
          <CheckPanel task={task} />
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <DecisionPanel task={task} />
          {task.steps === 8 && <SignPanel task={task} />}
          <FactsPanel task={task} />
          <QuestionsPanel task={task} />
        </div>
      </div>
    </>
  );
}

function useTaskUpdate(id: number) {
  const qc = useQueryClient();
  return (task: TaskDetail) => {
    qc.setQueryData(["task", id], task);
    void qc.invalidateQueries({ queryKey: ["tasks"] });
    void qc.invalidateQueries({ queryKey: ["task-board"] });
    void qc.invalidateQueries({ queryKey: ["task-results"] });
  };
}

function InputsPanel({ task }: { task: TaskDetail }) {
  const onDone = useTaskUpdate(task.id);
  const confirmM = useMutation({ mutationFn: () => api.confirmTaskInputs(task.id), onSuccess: onDone });
  const changed = task.inputs.filter((i) => i.changed);
  const confirmed = task.inputs_confirmed_at !== null;

  return (
    <Panel title="Исходные">
      {task.inputs.length === 0 ? (
        <p className="text-body-sm text-ink-2">Задание без исходных: работа начинается сразу.</p>
      ) : (
        <div>
          {task.inputs.map((i) => (
            <FileRow
              key={i.key}
              name={i.label}
              meta={
                i.version === null ? (
                  "ещё не готово"
                ) : i.changed ? (
                  <>
                    получена версия <Num>{i.confirmed_version}</Num>, теперь <Num>{i.version}</Num>
                  </>
                ) : (
                  <>
                    версия <Num>{i.version}</Num>
                  </>
                )
              }
              right={
                <>
                  {i.changed && <Badge variant="attention">Изменилось</Badge>}
                  {i.link && (
                    <Button asChild variant="secondary" size="sm">
                      <Link to={i.link}>Открыть</Link>
                    </Button>
                  )}
                </>
              }
            />
          ))}
        </div>
      )}
      {changed.length > 0 ? (
        <Notice tone="attention" title="Исходные изменились после получения">
          Подтвердите получение новых версий, иначе результат не пройдёт проверку.
        </Notice>
      ) : (
        confirmed && (
          <Notice tone="ok" title="У исполнителя действующие версии">
            Получение подтвердил {task.inputs_confirmed_by}, {formatDay(task.inputs_confirmed_at!, true)}.
          </Notice>
        )
      )}
      {task.can_confirm_inputs && !isAi(task) && !task.can_enter_for && task.inputs.length > 0 && (!confirmed || changed.length > 0) && (
        <div>
          <Button loading={confirmM.isPending} onClick={() => confirmM.mutate()}>
            {confirmed ? "Подтвердить получение новых версий" : "Подтвердить получение исходных"}
          </Button>
        </div>
      )}
      {confirmM.isError && (
        <Notice tone="danger" title="Получение не подтверждено">
          {confirmM.error.message}
        </Notice>
      )}
    </Panel>
  );
}

function WorkPanel({ task }: { task: TaskDetail }) {
  if (!task.work_hint && !task.work_link) return null;
  return (
    <Panel title="Работа">
      {task.work_hint && <p className="text-body-sm text-ink">{task.work_hint}</p>}
      {task.work_link && (
        <div>
          <Button asChild variant="secondary" size="sm">
            <Link to={task.work_link}>
              <ArrowUpRight aria-hidden="true" />
              Перейти к работе
            </Link>
          </Button>
        </div>
      )}
    </Panel>
  );
}

const RESULT_STATUS: Record<TaskResult["status"], React.ReactNode> = {
  submitted: <Badge variant="info">Сдан</Badge>,
  approved: <OriginMark kind="admit">Допущен</OriginMark>,
  returned: <Badge variant="attention">Возвращён</Badge>,
  superseded: <Badge>Заменён новой версией</Badge>,
};

function isAi(task: TaskDetail): boolean {
  return task.assignee.key === "ai:gip";
}

/** What the ИИ-ГИП is doing with the assignment: preparing, or waiting and why. */
function AiProgress({ task }: { task: TaskDetail }) {
  const onDone = useTaskUpdate(task.id);
  const retryM = useMutation({ mutationFn: () => api.retryAi(task.id), onSuccess: onDone });
  if (task.ai_working) {
    return (
      <Notice tone="info" title={`${AI_NAME} готовит версию`}>
        Сверяет исходные и пишет ответ. Страница обновится сама.
      </Notice>
    );
  }
  const last = task.events[task.events.length - 1];
  if (task.state === "approved" || task.state === "approval" || last?.kind !== "ai_waiting") return null;
  return (
    <Notice
      tone="attention"
      title={`${AI_NAME} ждёт`}
      action={
        <Button size="sm" variant="secondary" loading={retryM.isPending} onClick={() => retryM.mutate()}>
          <RotateCw aria-hidden="true" />
          Повторить
        </Button>
      }
    >
      {last.body}
      {retryM.isError && ` ${retryM.error.message}`}
    </Notice>
  );
}

function ResultPanel({ task }: { task: TaskDetail }) {
  const { user } = useAuth();
  const onDone = useTaskUpdate(task.id);
  const [files, setFiles] = React.useState<File[]>([]);
  const [note, setNote] = React.useState("");
  const forSomeoneElse = task.assignee.key !== `role:${user?.role}`;
  // Entering a result for someone else: the author is named, not assumed.
  const [madeBy, setMadeBy] = React.useState(forSomeoneElse ? "" : (user?.name ?? ""));
  const fileInput = React.useRef<HTMLInputElement>(null);
  const submitM = useMutation({
    mutationFn: () => api.submitTaskResult(task.id, { files, note, madeBy }),
    onSuccess: (t) => {
      setFiles([]);
      setNote("");
      if (fileInput.current) fileInput.current.value = "";
      onDone(t);
    },
  });
  return (
    <Panel
      title="Результат"
      meta={task.latest_version ? <Badge>версий: {task.results.length}</Badge> : undefined}
    >
      {task.views_required && <RoomViewsResult task={task} onDone={onDone} />}
      {task.results.length === 0 && !task.views_required && (
        <p className="text-body-sm text-ink-2">Результат ещё не сдан.</p>
      )}
      {task.results.map((r) => (
        <div key={r.version} className="flex flex-col gap-2 border-b border-line pb-4 last:border-b-0 last:pb-0">
          <div className="flex flex-wrap items-center gap-2">
            <Num className="text-label">v{r.version}</Num>
            {RESULT_STATUS[r.status]}
            <span className="text-body-sm text-ink-2">
              сдан {formatDay(r.submitted_at, true)}
              {!r.absent_section && ` · сделал ${r.made_by}`}
              {!r.absent_section && r.made_by !== r.entered_by && !r.how.includes("получено") && ` · внёс ${r.entered_by}`}
            </span>
            {r.how.includes("получено") && (
              // A long mark wraps on a phone instead of widening the page.
              <OriginMark kind="proxy" className="whitespace-normal">
                {r.how}
              </OriginMark>
            )}
          </div>
          {r.absent_section && (
            <OriginMark kind="proxy" className="self-start whitespace-normal">
              Внёс и допустил ГИП: в разделе «{r.absent_section}» нет человека
            </OriginMark>
          )}
          {r.approved_by && (
            <p className="text-body-sm text-ink-2">
              допустил {r.approved_by}
              {r.approved_at && ` ${formatDay(r.approved_at, true)}`}
            </p>
          )}
          {r.signature?.decision === "signed" && (
            <div className="flex flex-wrap items-center gap-2">
              <OriginMark kind={r.signature.stand_in ? "human" : "signed"} className="whitespace-normal">
                {r.signature.stand_in
                  ? `Принято за сторону «${r.signature.signer_label}»`
                  : `Подписал ${r.signature.signer_name}, ${r.signature.signer_label.toLowerCase()}`}
              </OriginMark>
              <span className="text-body-sm text-ink-2">{r.signature.how}</span>
            </div>
          )}
          {r.note && <p className="text-body-sm whitespace-pre-line text-ink">{r.note}</p>}
          {r.return_note && (
            <Notice
              tone="attention"
              title={
                r.signature?.decision === "returned"
                  ? `Вернул при подписи: ${r.signature.signer_name}`
                  : "Вернули на доработку"
              }
            >
              {r.return_note}
            </Notice>
          )}
          <div>
            {r.files.map((f) => (
              <FileRow key={f.name} name={f.name} href={f.url} meta={formatBytes(f.size)} />
            ))}
          </div>
        </div>
      ))}
      {isAi(task) && <AiProgress task={task} />}
      {task.can_submit && !isAi(task) && !task.can_enter_for && !task.views_required && (
        <form
          className="flex flex-col gap-4 rounded-md bg-sunken p-4"
          onSubmit={(e) => {
            e.preventDefault();
            submitM.mutate();
          }}
        >
          <Field label="Файлы результата" htmlFor="task-files" hint="Чертежи, ведомости, фото — всё, что сдаёте этой версией.">
            <Input
              id="task-files"
              ref={fileInput}
              type="file"
              multiple
              onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
            />
          </Field>
          {forSomeoneElse && (
            <Field label="Кто сделал" htmlFor="task-made-by" hint="Вы вносите результат за исполнителя: назовите автора.">
              <Input
                id="task-made-by"
                value={madeBy}
                placeholder={`Например: специалист раздела «${task.domain_label}»`}
                onChange={(e) => setMadeBy(e.target.value)}
              />
            </Field>
          )}
          <Field label="Что в этой версии" htmlFor="task-note">
            <Textarea id="task-note" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          {submitM.isError && (
            <Notice tone="danger" title="Результат не сдан">
              {submitM.error.message}
            </Notice>
          )}
          <div>
            <Button
              type="submit"
              disabled={files.length === 0 || (forSomeoneElse && !madeBy.trim())}
              loading={submitM.isPending}
            >
              <Upload aria-hidden="true" />
              Сдать на проверку
            </Button>
          </div>
        </form>
      )}
    </Panel>
  );
}

function CheckPanel({ task }: { task: TaskDetail }) {
  const latest = task.results[0];
  return (
    <Panel title="Проверка" meta={<OriginMark kind="code">Проверяет расчёт</OriginMark>}>
      {!latest ? (
        <p className="text-body-sm text-ink-2">Проверки запустятся, когда результат сдадут.</p>
      ) : (
        <div>
          {latest.checks.map((c) => (
            <div key={c.key} className="flex flex-wrap items-center gap-3 border-b border-line py-3 last:border-b-0">
              <div className="min-w-48 flex-1">
                <div className="text-label text-ink">{c.label}</div>
                {c.detail && <div className="text-body-sm text-ink-2">{c.detail}</div>}
              </div>
              <Badge variant={c.ok ? "ok" : "danger"}>{c.ok ? "Сходится" : "Не сходится"}</Badge>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

function DecisionPanel({ task }: { task: TaskDetail }) {
  const { user } = useAuth();
  const onDone = useTaskUpdate(task.id);
  const latest = task.results[0];
  const [open, setOpen] = React.useState(false);
  const [sure, setSure] = React.useState(false);
  const [returning, setReturning] = React.useState(false);
  const [why, setWhy] = React.useState("");
  const phone = useIsPhone();
  const approveM = useMutation({
    mutationFn: () => api.approveTask(task.id, latest!.version),
    onSuccess: (t) => {
      setOpen(false);
      onDone(t);
    },
  });
  const returnM = useMutation({
    mutationFn: () => api.returnTask(task.id, why),
    onSuccess: (t) => {
      setReturning(false);
      setWhy("");
      onDone(t);
    },
  });

  const failed = latest?.checks.filter((c) => !c.ok).length ?? 0;
  const code: [RuleState, React.ReactNode] = !latest
    ? ["off", "После сдачи"]
    : failed
      ? ["bad", `Не сходится: ${failed}`]
      : ["ok", "Всё сходится"];
  const admitted = task.results.find((r) => r.approved_by);
  const human: [RuleState, React.ReactNode] = admitted
    ? ["ok", `Допустил ${admitted.approved_by}`]
    : task.state === "approval"
      ? ["wait", "Ждёт решения"]
      : ["off", "После расчёта"];
  const after =
    task.signed_by === "none"
      ? "После допуска результат ляжет в «Документы» версией: он не подписывается."
      : task.signed_by === "stage"
        ? "После допуска результат войдёт в пакет стадии и подписывается вместе с её итогом."
        : `После допуска результат уйдёт пакетом на подпись: ${task.signed_by_label.toLowerCase()}.`;

  return (
    <Panel title="Допуск">
      <RuleRow
        code={code}
        ai={isAi(task) ? (latest ? ["ok", "Предложено"] : ["wait", "Готовит"]) : ["off", "Не участвует"]}
        human={human}
      />
      <p className="text-body-sm text-ink-2">
        Допускает {task.approver.label}, не исполнитель. {after}
      </p>
      {task.can_decide && latest && (
        <div className="flex flex-col gap-3">
          {phone ? (
            <AtComputer
              className="flex flex-col gap-3"
              what="Допуск результата"
              why="Допуск нельзя отменить: посмотрите файлы результата на большом экране."
            />
          ) : (
            <Button block onClick={() => setOpen(true)}>
              Допустить v{latest.version}
            </Button>
          )}
          {!returning ? (
            <Button block variant="secondary" onClick={() => setReturning(true)}>
              Вернуть на доработку
            </Button>
          ) : (
            <form
              className="flex flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                returnM.mutate();
              }}
            >
              <Field label="Что доработать" htmlFor="task-return">
                <Textarea id="task-return" rows={3} value={why} onChange={(e) => setWhy(e.target.value)} />
              </Field>
              <div className="flex gap-3">
                <Button type="submit" variant="secondary" disabled={!why.trim()} loading={returnM.isPending}>
                  Вернуть
                </Button>
                <Button type="button" variant="quiet" onClick={() => setReturning(false)}>
                  Отмена
                </Button>
              </div>
            </form>
          )}
        </div>
      )}
      {(approveM.error ?? returnM.error) && (
        <Notice tone="danger" title="Решение не записано">
          {(approveM.error ?? returnM.error)?.message}
        </Notice>
      )}
      {latest && (
        <Dialog
          open={open}
          onClose={() => setOpen(false)}
          title={`Допустить «${task.title}» v${latest.version}?`}
          description={`${after} Отменить допуск нельзя: изменения пойдут новой версией.`}
        >
          <div className="flex flex-col gap-4">
            <p className="text-body-sm text-ink-2">
              Допускает: <strong>{user?.name}</strong>. Сделал: {latest.made_by}
              {latest.made_by !== latest.entered_by && `, внёс: ${latest.entered_by}`}.
            </p>
            {latest.made_by === user?.name && (
              <p className="text-body-sm text-ink-2">
                Это ваш результат: другого участника для допуска нет. Так и запишется в истории.
              </p>
            )}
            <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
              <Checkbox checked={sure} onCheckedChange={(v) => setSure(v === true)} />
              <span>Я посмотрел результат и допускаю версию v{latest.version}.</span>
            </label>
            <div className="flex justify-end gap-3">
              <Button variant="secondary" onClick={() => setOpen(false)}>
                Отмена
              </Button>
              <Button disabled={!sure} loading={approveM.isPending} onClick={() => approveM.mutate()}>
                Допустить
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </Panel>
  );
}

/** Step 8: the outside party signs the admitted version, or it is entered for them with proof. */
function SignPanel({ task }: { task: TaskDetail }) {
  const onDone = useTaskUpdate(task.id);
  const latest = task.results[0];
  const [open, setOpen] = React.useState(false);
  const [sure, setSure] = React.useState(false);
  const [decision, setDecision] = React.useState<"signed" | "returned">("signed");
  const [note, setNote] = React.useState("");
  const [via, setVia] = React.useState("telegram");
  const [on, setOn] = React.useState(() => new Date().toISOString().slice(0, 10));
  const [proof, setProof] = React.useState<File[]>([]);
  const signM = useMutation({
    mutationFn: (d: "signed" | "returned") =>
      api.signTask(task.id, task.can_enter_signature ? { decision: d, note, via, on, files: proof } : { decision: d, note }),
    onSuccess: (t) => {
      setOpen(false);
      setNote("");
      setProof([]);
      onDone(t);
    },
  });
  const signature = task.results.find((r) => r.signature?.decision === "signed")?.signature;
  const label = task.signed_by_label.toLowerCase();
  const phone = useIsPhone();
  const acts = Boolean(latest) && (task.can_stand_in || task.can_sign || task.can_enter_signature);

  return (
    <Panel title="Подпись" meta={<OriginMark kind="signed">Снаружи</OriginMark>}>
      {task.signed_by === "stage" ? (
        <p className="text-body-sm text-ink-2">
          Подписывается в составе итога стадии: после допуска результат входит в пакет ворот.
        </p>
      ) : signature ? (
        <div className="flex flex-col gap-2">
          <OriginMark kind={signature.stand_in ? "human" : "signed"} className="whitespace-normal">
            {signature.stand_in
              ? `Принято за сторону «${signature.signer_label}»`
              : `Подписал ${signature.signer_name}, ${signature.signer_label.toLowerCase()}`}
          </OriginMark>
          <p className="text-body-sm text-ink-2">
            {signature.how} · {formatDay(signature.at, true)}
          </p>
          {signature.proof.map((f) => (
            <FileRow key={f.name} name={f.name} href={f.url} meta={formatBytes(f.size)} />
          ))}
        </div>
      ) : (
        <p className="text-body-sm text-ink-2">
          Подписывает {label}
          {task.signer_name ? `: ${task.signer_name}` : ""}. Фирма свой результат не подписывает.
        </p>
      )}
      {task.signed_by !== "stage" && !task.signer_name && !signature && (
        <Notice tone="attention" title="Человека за стороной нет">
          За сторону «{task.signed_by_label}» решает ГИП, с записью в истории. Человека можно отметить в «Команде».
        </Notice>
      )}
      {phone && acts && (
        <AtComputer
          className="flex flex-col gap-3"
          what="Подпись результата"
          why="Подпись относится к допущенной версии: посмотрите её на большом экране."
        />
      )}
      {!phone && task.can_stand_in && latest && (
        <div className="flex flex-col gap-3">
          <Button block onClick={() => setOpen(true)}>
            <UserPen aria-hidden="true" />
            Принять v{latest.version} за сторону
          </Button>
          <Field label="Замечания, если возвращаете" htmlFor="stand-in-note">
            <Textarea id="stand-in-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Button
            block
            variant="secondary"
            disabled={!note.trim()}
            loading={signM.isPending && signM.variables === "returned"}
            onClick={() => signM.mutate("returned")}
          >
            Вернуть с замечаниями
          </Button>
        </div>
      )}
      {!phone && task.can_sign && latest && (
        <div className="flex flex-col gap-3">
          <Button block onClick={() => setOpen(true)}>
            <PenLine aria-hidden="true" />
            Подписать v{latest.version}
          </Button>
          <Field label="Замечания, если возвращаете" htmlFor="sign-note">
            <Textarea id="sign-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Button
            block
            variant="secondary"
            disabled={!note.trim()}
            loading={signM.isPending && signM.variables === "returned"}
            onClick={() => signM.mutate("returned")}
          >
            Вернуть с замечаниями
          </Button>
        </div>
      )}
      {!phone && task.can_enter_signature && latest && (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            signM.mutate(decision);
          }}
        >
          <p className="text-body-sm text-ink-2">
            Пока {label} не работает в портале, его решение вносит уполномоченный: с тем, как и когда
            получено, и подтверждением.
          </p>
          <Field label="Решение" htmlFor="sign-decision">
            <Select
              id="sign-decision"
              value={decision}
              onChange={(e) => setDecision(e.target.value as "signed" | "returned")}
            >
              <option value="signed">Подписал v{latest.version}</option>
              <option value="returned">Вернул с замечаниями</option>
            </Select>
          </Field>
          <div className="flex flex-wrap gap-3">
            <Field label="Как получено" htmlFor="sign-via" className="min-w-40 flex-1">
              <Select id="sign-via" value={via} onChange={(e) => setVia(e.target.value)}>
                {RECEIVED_VIA.map(([key, text]) => (
                  <option key={key} value={key}>
                    {text}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Когда" htmlFor="sign-on" className="min-w-40 flex-1">
              <Input id="sign-on" type="date" value={on} onChange={(e) => setOn(e.target.value)} />
            </Field>
          </div>
          <Field
            label="Подтверждение"
            hint="Фото подписанного листа, снимок сообщения или письмо."
            htmlFor="sign-proof"
          >
            <Input
              id="sign-proof"
              type="file"
              multiple
              onChange={(e) => setProof(Array.from(e.target.files ?? []))}
            />
          </Field>
          <Field label={decision === "returned" ? "Замечания" : "Комментарий"} htmlFor="sign-entered-note">
            <Textarea id="sign-entered-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Button
            type="submit"
            disabled={proof.length === 0 || !on || (decision === "returned" && !note.trim())}
            loading={signM.isPending}
          >
            <UserPen aria-hidden="true" />
            Внести решение
          </Button>
        </form>
      )}
      {signM.error && (
        <Notice tone="danger" title="Подпись не записана">
          {signM.error.message}
        </Notice>
      )}
      {latest && (task.can_sign || task.can_stand_in) && (
        <Dialog
          open={open}
          onClose={() => setOpen(false)}
          title={`${task.can_stand_in ? "Принять" : "Подписать"} «${task.title}» v${latest.version}?`}
          description={
            task.can_stand_in
              ? `За сторону «${task.signed_by_label}» в команде никого нет: решение запишется на вас с пометкой «за сторону». Отменить нельзя.`
              : "Версия станет действующей и ляжет в «Документы» с вашей подписью. Изменения после подписи пойдут новой версией."
          }
        >
          <div className="flex flex-col gap-4">
            <p className="text-body-sm text-ink-2">
              Сделал: {latest.made_by}. Допустил: {latest.approved_by}.
            </p>
            <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
              <Checkbox checked={sure} onCheckedChange={(v) => setSure(v === true)} />
              <span>
                Я посмотрел пакет и {task.can_stand_in ? "принимаю" : "подписываю"} версию v{latest.version}.
              </span>
            </label>
            <div className="flex justify-end gap-3">
              <Button variant="secondary" onClick={() => setOpen(false)}>
                Отмена
              </Button>
              <Button
                disabled={!sure}
                loading={signM.isPending && signM.variables === "signed"}
                onClick={() => signM.mutate("signed")}
              >
                {task.can_stand_in ? "Принять" : "Подписать"}
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </Panel>
  );
}

function FactsPanel({ task }: { task: TaskDetail }) {
  const rows: [string, React.ReactNode][] = [
    [isAi(task) ? "Поручил" : "Выдал", task.issued_by],
    ["Раздел", task.domain_label],
    ["Стадия", task.stage_label],
    ["Исполнитель", task.assignee.label],
    ["Допускает", task.approver.label],
    [
      "Подписывает",
      task.signer_name ? `${task.signed_by_label}: ${task.signer_name}` : task.signed_by_label,
    ],
    ["Срок", task.due_date ? formatDay(task.due_date) : "не задан"],
    ["Чей ход", task.ball?.label ?? "ничей: задание закрыто"],
  ];
  if (task.norm_text) {
    rows.push([
      "Норма",
      task.norm_checked ? (
        task.norm_ref
      ) : (
        <span className="flex flex-col items-start gap-1">
          <Badge variant="attention">Нужно проверить по нормам</Badge>
          <span className="text-ink-2">{task.norm_text}</span>
        </span>
      ),
    ]);
  }
  return (
    <Panel title="Факты">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-body-sm">
        {rows.map(([k, v]) => (
          <React.Fragment key={k}>
            <dt className="text-ink-2">{k}</dt>
            <dd className="text-ink">{v}</dd>
          </React.Fragment>
        ))}
      </dl>
    </Panel>
  );
}

interface ProxyData {
  for_label: string;
  received: string;
}

function eventText(e: TaskEvent): string {
  const v = e.data.version ? `v${String(e.data.version)}` : "";
  const proxy = e.data.proxy as ProxyData | undefined;
  if (proxy) {
    const from = `${proxy.for_label}, получено ${proxy.received}`;
    if (e.kind === "comment") return `внёс вопрос участника (${from})`;
    if (e.kind === "inputs_confirmed") return `внёс: участник получил исходные (${from})`;
    if (e.kind === "result") return `внёс результат ${v} за участника (${from})`;
  }
  switch (e.kind) {
    case "issued":
      return "выдал задание";
    case "inputs_confirmed":
      return "подтвердил получение исходных";
    case "result":
      return `сдал результат ${v}${e.data.passed ? "" : " — проверка не прошла"}`;
    case "checks_failed":
      return `при допуске ${v} расчёт не сошёлся`;
    case "returned":
      return "вернул на доработку";
    case "approved":
      return `допустил ${v}`;
    case "signed":
      // With the stage result; records made before the mark carry it in the signer's name.
      if (e.data.stage && (e.data.stand_in || e.author_name.includes("(за сторону: человека нет)")))
        return `принял ${v} в составе итога стадии`;
      if (e.data.stand_in) return `принял ${v} за сторону «${String(e.data.signer)}»: человека за ней нет`;
      return e.data.entered
        ? `внёс подпись: ${String(e.data.signer_name)} подписал ${v}`
        : `подписал ${v}`;
    case "sign_returned":
      if (e.data.stand_in) return `вернул ${v} за сторону «${String(e.data.signer)}»: человека за ней нет`;
      return e.data.entered
        ? `внёс: ${String(e.data.signer_name)} вернул ${v} с замечаниями`
        : `вернул ${v} с замечаниями`;
    case "ai_waiting":
      return "ждёт";
    default:
      return "";
  }
}

// The brief and results have their own panels: the history repeats only what is said here.
const SHOWN_BODY = new Set(["comment", "returned", "sign_returned", "ai_waiting", "checks_failed", "approved"]);

function QuestionsPanel({ task }: { task: TaskDetail }) {
  const onDone = useTaskUpdate(task.id);
  const [body, setBody] = React.useState("");
  const askM = useMutation({
    mutationFn: () => api.commentTask(task.id, body),
    onSuccess: (t) => {
      setBody("");
      onDone(t);
    },
  });
  return (
    <Panel title="Ход и вопросы">
      <ol className="flex flex-col gap-3">
        {task.events.map((e) => (
          <li key={e.id} className="text-body-sm">
            <span className="text-label text-ink">{e.author_name}</span>{" "}
            <span className="text-ink-2">
              {e.kind === "comment" && !e.data.proxy ? "спрашивает" : eventText(e)} ·{" "}
              {formatDay(e.created_at, true)}
            </span>
            {e.body && SHOWN_BODY.has(e.kind) && <p className="mt-1 text-ink">{e.body}</p>}
          </li>
        ))}
      </ol>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          askM.mutate();
        }}
      >
        <Field label="Вопрос" htmlFor="task-question">
          <Textarea
            id="task-question"
            rows={2}
            value={body}
            placeholder="Вопрос ведущему объекта или исполнителю"
            onChange={(e) => setBody(e.target.value)}
          />
        </Field>
        <div>
          <Button type="submit" variant="secondary" size="sm" disabled={!body.trim()} loading={askM.isPending}>
            <Send aria-hidden="true" />
            Спросить
          </Button>
        </div>
      </form>
    </Panel>
  );
}
