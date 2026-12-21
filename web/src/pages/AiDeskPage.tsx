import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Repeat, RotateCw, Sparkles } from "lucide-react";
import * as React from "react";
import { Link, useNavigate } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import { DigestPanel } from "@/pages/AiRoutinesPage";
import {
  AI_NAME,
  Badge,
  Button,
  Card,
  Field,
  KeyFigure,
  Notice,
  OriginMark,
  Panel,
  RuleRow,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  Textarea,
  YourTurn,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import type { AiDesk, AiDeskItem } from "@/types/api";

/** The ИИ-ГИП's desk: instruct, see what waits for approval, what is in work, what was done. */
export function AiDeskPage() {
  const deskQ = useQuery({
    queryKey: ["ai-desk"],
    queryFn: api.getAiDesk,
    refetchInterval: (q) => ((q.state.data?.working ?? []).some((w) => w.working) ? 3000 : 30000),
  });
  const desk = deskQ.data;
  const routinesQ = useQuery({ queryKey: ["ai-routines"], queryFn: api.aiRoutines });

  return (
    <>
      <PageHeader
        title={AI_NAME}
        sub="Рутину ведёт ИИ-ГИП: готовит, сверяет, напоминает. Расчёт проверяет, вы утверждаете. Без вашего утверждения ничего не меняется."
        actions={
          <Button asChild variant="secondary">
            <Link to="/ai/routines">
              <Repeat aria-hidden="true" />
              Постоянные поручения
            </Link>
          </Button>
        }
      />
      {deskQ.isError && (
        <Notice tone="danger" title="Страница не открылась">
          {deskQ.error.message}
        </Notice>
      )}
      {desk && (
        <div className="flex flex-col gap-6">
          <InstructCard desk={desk} />
          <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-4">
            <Card className="p-5">
              <KeyFigure
                label="Ждут вашего утверждения"
                value={desk.waiting.filter((w) => w.my_turn).length}
                hint={desk.waiting_oldest_at ? `самое старое: ${formatDay(desk.waiting_oldest_at, true)}` : "ничего не ждёт"}
              />
            </Card>
            <Card className="p-5">
              <KeyFigure
                label="В работе"
                value={desk.working.length}
                hint={desk.working.some((w) => w.waiting_reason) ? "есть ждущие: см. ниже" : "готовит ИИ-ГИП"}
              />
            </Card>
            <Card className="p-5">
              <KeyFigure label="Сделано за неделю" value={desk.done_week} hint="утверждённых поручений по объекту" />
            </Card>
            <Card className="p-5">
              <KeyFigure
                label="Возвращено на доработку"
                value={`${desk.returned} из ${desk.decided}`}
                hint="решений по результатам ИИ-ГИП"
              />
            </Card>
          </div>
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
            <div className="flex min-w-0 flex-col gap-6">
              <Panel
                title="Ждёт утверждения"
                meta={desk.waiting.length > 0 && <Badge variant="attention" icon={false}>{desk.waiting.length}</Badge>}
              >
                {desk.waiting.length === 0 ? (
                  <p className="text-body-sm text-ink-2">Предложений на утверждение нет.</p>
                ) : (
                  <ul className="flex flex-col">
                    {desk.waiting.map((w) => (
                      <WaitingRow key={w.id} item={w} />
                    ))}
                  </ul>
                )}
              </Panel>
              <Panel title="В работе">
                {desk.working.length === 0 ? (
                  <p className="text-body-sm text-ink-2">Сейчас ИИ-ГИП ничего не готовит.</p>
                ) : (
                  <ul className="flex flex-col">
                    {desk.working.map((w) => (
                      <WorkingRow key={w.id} item={w} />
                    ))}
                  </ul>
                )}
              </Panel>
              <Panel title="Сделано">
                {desk.done.length === 0 ? (
                  <p className="text-body-sm text-ink-2">Решений по поручениям пока нет.</p>
                ) : (
                  <DoneTable items={desk.done} />
                )}
              </Panel>
            </div>
            <div className="flex min-w-0 flex-col gap-6">
              {routinesQ.data && <DigestPanel data={routinesQ.data} />}
              <Panel title="Как это устроено">
                <RuleRow
                  code={["ok", "Считает и проверяет"]}
                  ai={["ok", "Готовит и предлагает"]}
                  human={["wait", "Решаете вы"]}
                />
                <p className="text-body-sm text-ink-2">
                  Поручение ИИ-ГИП идёт тем же путём, что и задание человеку: исходные, работа, результат,
                  проверка, утверждение. Утверждает тот, кто поручил.
                </p>
              </Panel>
              <Panel title="Доля возвращённых">
                <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 text-body-sm">
                  {desk.classes.map((c) => (
                    <React.Fragment key={c.ai_class}>
                      <dt className="text-ink-2">{c.label}</dt>
                      <dd className="font-mono text-data text-ink">
                        {c.decided ? `${c.returned} из ${c.decided}` : "—"}
                      </dd>
                    </React.Fragment>
                  ))}
                </dl>
              </Panel>
              <Panel title="Чего ИИ-ГИП не делает">
                <ul className="flex flex-col gap-3 text-body-sm">
                  {[
                    ["Не меняет модель, документы и деньги", "Только после вашего утверждения"],
                    ["Не подписывает за инженера", "Конструкции, газ, электробезопасность"],
                    ["Не пишет от вашего имени", "Наружу уходит только утверждённое"],
                    ["Не видит больше поручившего", "Работает в правах человека, который поручил"],
                  ].map(([title, sub]) => (
                    <li key={title}>
                      <div className="text-label text-ink">{title}</div>
                      <div className="text-ink-2">{sub}</div>
                    </li>
                  ))}
                </ul>
              </Panel>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function InstructCard({ desk }: { desk: AiDesk }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [text, setText] = React.useState("");
  const instructM = useMutation({
    mutationFn: (payload: { text?: string; key?: string }) => api.instructAi(payload),
    onSuccess: (task) => {
      setText("");
      void qc.invalidateQueries({ queryKey: ["ai-desk"] });
      void qc.invalidateQueries({ queryKey: ["tasks"] });
      navigate(`/tasks/${task.id}`);
    },
  });

  return (
    <Card className="flex flex-col gap-4 p-5">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          instructM.mutate({ text });
        }}
      >
        <Field label="Что поручить" htmlFor="ai-instruct" className="min-w-64 flex-1">
          <Textarea
            id="ai-instruct"
            rows={2}
            value={text}
            placeholder="Например: подготовь список того, что перемерить на объекте"
            onChange={(e) => setText(e.target.value)}
          />
        </Field>
        <Button type="submit" disabled={!text.trim()} loading={instructM.isPending && !!text}>
          <Sparkles aria-hidden="true" />
          Поручить
        </Button>
      </form>
      {desk.quick.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-caption text-ink-3">Часто поручают на стадии «{desk.stage_label}»</span>
          {desk.quick.map((q) => (
            <Button
              key={q.key}
              size="sm"
              variant="secondary"
              disabled={instructM.isPending}
              onClick={() => instructM.mutate({ key: q.key })}
            >
              {q.title}
            </Button>
          ))}
        </div>
      )}
      {!desk.gateway_ready && (
        <Notice tone="attention" title="Шлюз моделей не настроен">
          Поручения будут ждать, пока у портала нет ключа шлюза.
        </Notice>
      )}
      {instructM.isError && (
        <Notice tone="danger" title="Поручение не создано">
          {instructM.error.message}
        </Notice>
      )}
    </Card>
  );
}

function WaitingRow({ item }: { item: AiDeskItem }) {
  return (
    <li className="flex flex-wrap items-start gap-3 border-b border-line py-3 first:pt-0 last:border-b-0 last:pb-0">
      <div className="min-w-48 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          {item.my_turn && <YourTurn />}
          <OriginMark kind="ai" />
          {item.checks_ok && <OriginMark kind="code">Проверено расчётом</OriginMark>}
        </div>
        <div className="mt-1 text-label text-ink">{item.title}</div>
        <p className="line-clamp-2 text-body-sm text-ink-2">{item.excerpt}</p>
        <div className="text-caption text-ink-3">
          поручил {item.issued_by} · {item.class_label}
        </div>
      </div>
      <Button asChild size="sm" variant="secondary">
        <Link to={`/tasks/${item.id}`}>Проверить</Link>
      </Button>
    </li>
  );
}

function WorkingRow({ item }: { item: AiDeskItem }) {
  const qc = useQueryClient();
  const retryM = useMutation({
    mutationFn: () => api.retryAi(item.id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["ai-desk"] }),
  });
  return (
    <li className="flex flex-wrap items-start gap-3 border-b border-line py-3 first:pt-0 last:border-b-0 last:pb-0">
      <div className="min-w-48 flex-1">
        <Link to={`/tasks/${item.id}`} className="text-label text-brand hover:underline">
          {item.title}
        </Link>
        <div className="text-body-sm text-ink-2">
          поручил {item.issued_by} · {item.class_label}
        </div>
        {item.waiting_reason && <p className="mt-1 text-body-sm text-attention-ink">{item.waiting_reason}</p>}
      </div>
      {item.working ? (
        <Badge variant="info">Готовит</Badge>
      ) : item.waiting_reason ? (
        <Button size="sm" variant="secondary" loading={retryM.isPending} onClick={() => retryM.mutate()}>
          <RotateCw aria-hidden="true" />
          Повторить
        </Button>
      ) : (
        <Badge variant="info">{item.state_label}</Badge>
      )}
    </li>
  );
}

function DoneTable({ items }: { items: AiDeskItem[] }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <THead>
          <TR>
            <TH>Поручение</TH>
            <TH>Кто поручил</TH>
            <TH>Что получилось</TH>
            <TH>Утверждение</TH>
          </TR>
        </THead>
        <TBody>
          {items.map((d) => (
            <TR key={d.id}>
              <TD>
                <Link to={`/tasks/${d.id}`} className="text-label text-brand hover:underline">
                  {d.title}
                </Link>
              </TD>
              <TD className="text-body-sm">{d.issued_by}</TD>
              <TD className="max-w-80 text-body-sm">
                <span className="line-clamp-2">{d.excerpt}</span>
              </TD>
              <TD>
                {d.state === "approved" ? (
                  <OriginMark kind="human">{d.decided_by ?? "Утверждено"}</OriginMark>
                ) : (
                  <Badge variant="attention">Возвращено</Badge>
                )}
              </TD>
            </TR>
          ))}
        </TBody>
      </Table>
    </div>
  );
}
