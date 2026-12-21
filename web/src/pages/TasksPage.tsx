import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ListPlus, Plus, RotateCcw } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";

import { PageHeader } from "@/components/layout";
import { TaskStateMark, TaskStep } from "@/components/tasks";
import {
  Badge,
  Button,
  Checkbox,
  Field,
  Input,
  KeyFigure,
  Notice,
  Panel,
  Progress,
  Select,
  Sheet,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  Tabs,
  TabsList,
  TabsTrigger,
  Textarea,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { DOMAIN_OPTIONS } from "@/lib/glossary";
import type { TaskBoard, TaskSummary } from "@/types/api";

/**
 * «Задания»: all work on the object. A stage's assignments come from the object template;
 * the ГИП issues his own to anyone. Every assignment goes the same eight steps.
 */
export function TasksPage() {
  const qc = useQueryClient();
  const { user } = useAuth();
  const isGip = hasRole(user, "gip");
  const [params, setParams] = useSearchParams();
  const [issuing, setIssuing] = React.useState(false);
  const boardQ = useQuery({ queryKey: ["task-board"], queryFn: api.getTaskBoard });
  const tasksQ = useQuery({ queryKey: ["tasks"], queryFn: () => api.listTasks() });
  const issueM = useMutation({
    mutationFn: (stage: string) => api.issueStage(stage),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["tasks"] });
      void qc.invalidateQueries({ queryKey: ["task-board"] });
    },
  });

  const tasks = tasksQ.data ?? [];
  const stages = (boardQ.data?.stages ?? []).filter((s) => s.template_tasks > 0 || s.issued > 0);
  const working = [...stages].reverse().find((s) => s.issued > 0) ?? stages[0];
  const tab = params.get("tab") ?? (working ? `stage:${working.key}` : "all");
  const stage = tab.startsWith("stage:") ? stages.find((s) => `stage:${s.key}` === tab) : undefined;

  const mine = tasks.filter((t) => t.my_turn);
  const signed = tasks.filter((t) => t.state === "signed");
  const shown =
    tab === "mine" ? mine : tab === "signed" ? signed : stage ? tasks.filter((t) => t.stage === stage.key) : tasks;

  return (
    <>
      <PageHeader
        title="Задания"
        sub="Вся работа по объекту. Задания стадии приходят из шаблона объекта; своё ГИП выдаёт любому участнику."
        actions={
          isGip && (
            <Button onClick={() => setIssuing(true)} disabled={!boardQ.data}>
              <Plus aria-hidden="true" />
              Выдать задание
            </Button>
          )
        }
      />
      <Tabs value={tab} onValueChange={(value) => setParams({ tab: value }, { replace: true })}>
        <TabsList aria-label="Задания">
          {stages.map((s) => (
            <TabsTrigger key={s.key} value={`stage:${s.key}`}>
              Стадия «{s.name}» <span className="text-ink-3">· {s.issued}</span>
            </TabsTrigger>
          ))}
          <TabsTrigger value="mine">
            Ждут меня <span className="text-ink-3">· {mine.length}</span>
          </TabsTrigger>
          <TabsTrigger value="all">
            Все <span className="text-ink-3">· {tasks.length}</span>
          </TabsTrigger>
          <TabsTrigger value="signed">
            Подписанные <span className="text-ink-3">· {signed.length}</span>
          </TabsTrigger>
        </TabsList>
      </Tabs>

      <div className="mt-6 flex flex-col gap-6">
        {stage && stage.issued > 0 && (
          <div className="rounded-lg border border-line bg-surface p-5">
            <Progress
              value={Math.round((stage.approved / stage.issued) * 100)}
              label={`Готово ${stage.approved} из ${stage.issued} заданий стадии «${stage.name}»: допущены или подписаны`}
            />
          </div>
        )}
        {stage && isGip && stage.not_issued.length > 0 && (
          <Notice
            tone="attention"
            title={`Шаблон объекта: ещё не выдано заданий стадии «${stage.name}» — ${stage.not_issued.length}`}
            action={
              <Button size="sm" loading={issueM.isPending} onClick={() => issueM.mutate(stage.key)}>
                <ListPlus aria-hidden="true" />
                Выдать задания стадии
              </Button>
            }
          >
            {stage.not_issued.join(", ")}.
          </Notice>
        )}
        {issueM.isError && (
          <Notice tone="danger" title="Задания не выданы">
            {issueM.error.message}
          </Notice>
        )}

        {shown.length === 0 ? (
          <p className="text-body-sm text-ink-2">
            {tab === "mine" ? "Сейчас ничего не ждёт вашего хода." : "Заданий здесь пока нет."}
          </p>
        ) : (
          <TaskTable tasks={shown} />
        )}

        {isGip && <MetricsPanel stage={stage?.key} />}

        <Notice tone="info" title="Каждое задание проходит одни и те же восемь шагов">
          Задание → Исходные → Работа → Результат → Расчёт → Проверка → Пакет → Подпись. Внутри
          результат допускают, подписывают снаружи. Подписанный результат ложится в «Документы»
          версией.
        </Notice>
      </div>

      {boardQ.data && (
        <Sheet open={issuing} onClose={() => setIssuing(false)} title="Выдать задание">
          <TaskForm board={boardQ.data} defaultStage={working?.key} onDone={() => setIssuing(false)} />
        </Sheet>
      )}
    </>
  );
}

function TaskTable({ tasks }: { tasks: TaskSummary[] }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-surface">
      <Table>
        <THead>
          <TR>
            <TH>Задание</TH>
            <TH>Раздел</TH>
            <TH>Исполнитель</TH>
            <TH>Шаг</TH>
            <TH>Срок</TH>
            <TH>Состояние</TH>
          </TR>
        </THead>
        <TBody>
          {tasks.map((t) => (
            <TR key={t.id}>
              <TD>
                <Link to={`/tasks/${t.id}`} className="text-label text-brand hover:underline">
                  {t.title}
                </Link>
              </TD>
              <TD className="text-body-sm">{t.domain_label}</TD>
              <TD className="text-body-sm">{t.assignee.label}</TD>
              <TD>
                <TaskStep task={t} />
              </TD>
              <TD className="text-body-sm whitespace-nowrap">{t.due_date ? formatDay(t.due_date) : "—"}</TD>
              <TD>
                {t.rework_note ? (
                  <Badge variant="attention" icon={RotateCcw}>
                    Переделка: {t.rework_note}
                  </Badge>
                ) : (
                  <TaskStateMark task={t} />
                )}
              </TD>
            </TR>
          ))}
        </TBody>
      </Table>
    </div>
  );
}

function days(hours: number): string {
  if (hours < 24) return `${hours.toLocaleString("ru-RU")} ч`;
  return `${(Math.round((hours / 24) * 10) / 10).toLocaleString("ru-RU")} дн.`;
}

/** Э7: how long admission takes and what went back for rework. */
function MetricsPanel({ stage }: { stage?: string }) {
  const q = useQuery({ queryKey: ["tasks", "metrics", stage ?? ""], queryFn: () => api.taskMetrics(stage) });
  const m = q.data;
  if (!m || m.results === 0) return null;
  return (
    <Panel title={stage ? "Показатели стадии" : "Показатели"}>
      <div className="flex flex-wrap gap-8">
        <KeyFigure
          label="Допуск в среднем"
          value={m.admission_avg_hours === null ? "—" : days(m.admission_avg_hours)}
          hint="от сдачи результата до решения"
        />
        <KeyFigure label="Ушло на переделку" value={`${m.reworked} из ${m.results}`} hint="версий результата" />
      </div>
      {m.reworks.length > 0 && (
        <ul className="flex flex-col gap-1 text-body-sm text-ink-2">
          {m.reworks.map((r) => (
            <li key={`${r.task_id}-${r.version}`}>
              <Link to={`/tasks/${r.task_id}`} className="text-brand hover:underline">
                {r.title}
              </Link>
              , v{r.version}: {r.reason}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

const taskSchema = z.object({
  title: z.string().trim().min(1, "Назовите задание").max(200),
  brief: z.string().trim().min(1, "Напишите, что сделать"),
  domain: z.string().min(1),
  stage: z.string().min(1),
  assignee: z.string().min(1, "Выберите исполнителя"),
  due_date: z.string().optional(),
  inputs: z.array(z.string()),
  checks: z.array(z.string()).min(1, "Нужна хотя бы одна проверка"),
  signed_by: z.string(),
});
type TaskValues = z.infer<typeof taskSchema>;

function TaskForm({
  board,
  defaultStage,
  onDone,
}: {
  board: TaskBoard;
  defaultStage?: string;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const form = useForm<TaskValues>({
    resolver: zodResolver(taskSchema),
    defaultValues: {
      title: "",
      brief: "",
      domain: DOMAIN_OPTIONS[0]?.code ?? "",
      stage: defaultStage ?? board.stages[0]?.key ?? "",
      assignee: "",
      due_date: "",
      inputs: [],
      checks: ["result_files", "inputs_current"],
      signed_by: "stage",
    },
  });
  const createM = useMutation({
    mutationFn: (v: TaskValues) =>
      api.createTask({
        title: v.title,
        brief: v.brief,
        domain: v.domain,
        stage: v.stage,
        assignee: v.assignee,
        due_date: v.due_date || null,
        inputs: v.inputs.map((key) => {
          const input = board.input_kinds.find((i) => i.key === key);
          return { kind: input?.kind ?? key, ref: input?.ref ?? null };
        }),
        checks: v.checks,
        signed_by: v.signed_by,
      }),
    onSuccess: (task) => {
      void qc.invalidateQueries({ queryKey: ["tasks"] });
      void qc.invalidateQueries({ queryKey: ["task-board"] });
      onDone();
      navigate(`/tasks/${task.id}`);
    },
  });
  const errors = form.formState.errors;
  const picked = (name: "inputs" | "checks", key: string) => form.watch(name).includes(key);
  const toggle = (name: "inputs" | "checks", key: string, on: boolean) => {
    const now = form.getValues(name);
    form.setValue(name, on ? [...now, key] : now.filter((k) => k !== key), { shouldValidate: true });
  };

  return (
    <form className="flex flex-col gap-5" onSubmit={form.handleSubmit((v) => createM.mutate(v))} noValidate>
      <Field label="Задание" htmlFor="task-title" error={errors.title?.message}>
        <Input id="task-title" {...form.register("title")} placeholder="Например: Фото узлов перекрытия" />
      </Field>
      <Field label="Что сделать" htmlFor="task-brief" error={errors.brief?.message}>
        <Textarea id="task-brief" rows={3} {...form.register("brief")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Раздел" htmlFor="task-domain">
          <Select id="task-domain" {...form.register("domain")}>
            {DOMAIN_OPTIONS.map((d) => (
              <option key={d.code} value={d.code}>
                {d.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Стадия" htmlFor="task-stage">
          <Select id="task-stage" {...form.register("stage")}>
            {board.stages.map((s) => (
              <option key={s.key} value={s.key}>
                {s.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Исполнитель" htmlFor="task-assignee" error={errors.assignee?.message}>
          <Select id="task-assignee" {...form.register("assignee")}>
            <option value="">Выберите</option>
            {board.parties.map((p) => (
              <option key={p.key} value={p.key}>
                {p.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Срок" htmlFor="task-due">
          <Input id="task-due" type="date" {...form.register("due_date")} />
        </Field>
      </div>
      {(board.signers ?? []).length > 0 && (
        <Field
          label="Кто подписывает результат"
          hint="Допускает ведущий объекта, подписывает сторона вне фирмы. Справка и черновик не подписываются."
          htmlFor="task-signed-by"
        >
          <Select id="task-signed-by" {...form.register("signed_by")}>
            {(board.signers ?? []).map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </Select>
        </Field>
      )}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-label text-ink">Исходные</legend>
        {board.input_kinds.map((i) => (
          <label key={i.key} className="flex cursor-pointer items-center gap-3 text-body-sm text-ink">
            <Checkbox checked={picked("inputs", i.key)} onCheckedChange={(v) => toggle("inputs", i.key, v === true)} />
            <span className="flex-1">{i.label}</span>
            <span className="text-caption text-ink-3">{i.version ? `версия ${i.version}` : "ещё не готово"}</span>
          </label>
        ))}
      </fieldset>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-label text-ink">Проверка расчётом</legend>
        {board.checks.map((c) => (
          <label key={c.key} className="flex cursor-pointer items-center gap-3 text-body-sm text-ink">
            <Checkbox checked={picked("checks", c.key)} onCheckedChange={(v) => toggle("checks", c.key, v === true)} />
            {c.label}
          </label>
        ))}
        {errors.checks && (
          <p role="alert" className="text-body-sm text-danger-ink">
            {errors.checks.message}
          </p>
        )}
      </fieldset>
      {createM.isError && (
        <Notice tone="danger" title="Задание не выдано">
          {createM.error.message}
        </Notice>
      )}
      <div className="flex justify-end gap-3">
        <Button type="button" variant="secondary" onClick={onDone}>
          Отмена
        </Button>
        <Button type="submit" loading={createM.isPending}>
          Выдать задание
        </Button>
      </div>
    </form>
  );
}
