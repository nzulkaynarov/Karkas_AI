import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PenLine } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import {
  AI_NAME,
  Badge,
  Button,
  Notice,
  OriginMark,
  Panel,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  Tabs,
  TabsList,
  TabsTrigger,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import type { AiRoutine, AiRoutines } from "@/types/api";

/** «ИИ-ГИП» → «Постоянные поручения»: what the ИИ-ГИП does by itself, from the object template. */
export function AiRoutinesPage() {
  const qc = useQueryClient();
  const routinesQ = useQuery({ queryKey: ["ai-routines"], queryFn: api.aiRoutines, refetchInterval: 30000 });
  const toggleM = useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean }) => api.setAiRoutine(key, enabled),
    onSuccess: (view) => qc.setQueryData(["ai-routines"], view),
  });
  const [stage, setStage] = React.useState("all");
  const data = routinesQ.data;

  // One tab per stage (the approved design): a routine on several stages shows under each.
  const stages = React.useMemo(() => {
    const seen = new Map<string, { label: string; count: number }>();
    const add = (key: string, label: string) => {
      const s = seen.get(key) ?? { label, count: 0 };
      s.count += 1;
      seen.set(key, s);
    };
    for (const r of data?.items ?? []) r.stages.forEach((key, i) => add(key, r.stage_names?.[i] ?? key));
    for (const r of data?.items ?? []) if (r.stages.length === 0) add("*", r.stage_label);
    return [...seen.entries()];
  }, [data]);
  const shown = (data?.items ?? []).filter(
    (r) => stage === "all" || (stage === "*" ? r.stages.length === 0 : r.stages.includes(stage)),
  );

  return (
    <>
      <nav aria-label="Путь" className="mb-2 text-body-sm text-ink-2">
        <Link to="/ai" className="hover:underline">
          {AI_NAME}
        </Link>{" "}
        / Постоянные поручения
      </nav>
      <PageHeader
        title="Постоянные поручения"
        sub="Что ИИ-ГИП делает сам по событию или по расписанию. Любое можно выключить."
      />
      {routinesQ.isError && (
        <Notice tone="danger" title="Страница не открылась">
          {routinesQ.error.message}
        </Notice>
      )}
      {toggleM.isError && (
        <Notice tone="danger" title="Не переключилось" className="mb-4">
          {toggleM.error.message}
        </Notice>
      )}
      {data && (
        <div className="flex flex-col gap-6">
          <Tabs value={stage} onValueChange={setStage}>
            <TabsList aria-label="Стадии">
              <TabsTrigger value="all">Все поручения · {data.items.length}</TabsTrigger>
              {stages.map(([key, s]) => (
                <TabsTrigger key={key} value={key}>
                  {s.label} · {s.count}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          <RoutinesTable
            items={shown}
            canEdit={data.can_edit}
            pending={toggleM.isPending}
            onToggle={(key, enabled) => toggleM.mutate({ key, enabled })}
          />
          <div className="grid items-start gap-6 lg:grid-cols-2">
            <DigestPanel data={data} />
            <div className="flex min-w-0 flex-col gap-6">
              <Panel title="Что идёт без допуска">
                <div>
                  <OriginMark kind="ai">{AI_NAME}</OriginMark>
                </div>
                <p className="text-body-sm text-ink">
                  Сводки и черновые фото ИИ-ГИП готовит сам: они ничего не меняют. Всё остальное ждёт человека из
                  столбца «Кто допускает».
                </p>
              </Panel>
              <Panel title="Что поручить нельзя">
                <div>
                  <Badge variant="attention" icon={PenLine}>
                    Нужна подпись инженера
                  </Badge>
                </div>
                <p className="text-body-sm text-ink">
                  Конструкции, газ и электробезопасность нельзя поручить ИИ-ГИП: он готовит материалы, подпись ставит
                  инженер.
                </p>
              </Panel>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function RoutinesTable({
  items,
  canEdit,
  pending,
  onToggle,
}: {
  items: AiRoutine[];
  canEdit: boolean;
  pending: boolean;
  onToggle: (key: string, enabled: boolean) => void;
}) {
  const toggle = (r: AiRoutine) => (
    <div className="flex flex-wrap items-center gap-2">
      <Badge variant={r.enabled ? "ok" : "neutral"}>{r.enabled ? "Включено" : "Выключено"}</Badge>
      {canEdit && (
        <Button
          size="sm"
          variant="quiet"
          disabled={pending}
          aria-label={`${r.enabled ? "Выключить" : "Включить"}: ${r.title}`}
          onClick={() => onToggle(r.key, !r.enabled)}
        >
          {r.enabled ? "Выключить" : "Включить"}
        </Button>
      )}
    </div>
  );
  const approver = (r: AiRoutine) =>
    r.auto ? <OriginMark kind="ai">Сам, без допуска</OriginMark> : r.approver_label;
  return (
    <>
      {/* A phone gets cards: the table would widen the page. */}
      <ul className="flex flex-col gap-4 md:hidden" aria-label="Постоянные поручения">
        {items.map((r) => (
          <li key={r.key} className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
            <div className="flex flex-col gap-1">
              <span className="text-caption text-ink-2">{r.stage_label}</span>
              <span className="text-label text-ink">{r.title}</span>
            </div>
            <dl className="grid grid-cols-1 gap-2 text-body-sm">
              <div>
                <dt className="text-ink-2">Когда запускается</dt>
                <dd className="text-ink">{r.when}</dd>
              </div>
              <div>
                <dt className="text-ink-2">Что готовит</dt>
                <dd className="text-ink">{r.prepares}</dd>
              </div>
              <div>
                <dt className="text-ink-2">Кто допускает</dt>
                <dd className="text-ink">{approver(r)}</dd>
              </div>
            </dl>
            <div className="text-body-sm text-ink-2">
              <RunCell routine={r} />
            </div>
            {toggle(r)}
          </li>
        ))}
      </ul>
      <div className="hidden md:block">
        {/* Narrower than 1366 px (plan Ш4) the stages go under the instruction's name. */}
        <Table className="wide:min-w-250">
          <THead>
            <TR>
              <TH className="hidden wide:table-cell">Стадия</TH>
              <TH>Поручение</TH>
              <TH>Когда запускается</TH>
              <TH>Что готовит</TH>
              <TH>Кто допускает</TH>
              <TH>Как идёт</TH>
              <TH>
                <span className="sr-only">Включено</span>
              </TH>
            </TR>
          </THead>
          <TBody>
            {items.map((r) => (
              <TR key={r.key}>
                <TD className="hidden text-ink-2 wide:table-cell">{r.stage_label}</TD>
                <TD>
                  <div className="text-label text-ink">{r.title}</div>
                  <div className="text-body-sm text-ink-2 wide:hidden">{r.stage_label}</div>
                </TD>
                <TD>{r.when}</TD>
                <TD>{r.prepares}</TD>
                <TD>{approver(r)}</TD>
                <TD className="text-ink-2">
                  <RunCell routine={r} />
                </TD>
                <TD>{toggle(r)}</TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </div>
    </>
  );
}

function RunCell({ routine: r }: { routine: AiRoutine }) {
  if (r.runs === 0) return <>ещё не запускалось</>;
  return (
    <div className="flex flex-col gap-1">
      <span>
        запусков: <span className="font-mono text-data text-ink">{r.runs}</span>
      </span>
      {!r.auto && (
        <span>
          возвращено:{" "}
          <span className="font-mono text-data text-ink">
            {r.returned_pct === null ? "—" : `${r.returned_pct}% (${r.returned} из ${r.decided})`}
          </span>
        </span>
      )}
      {r.last && (
        <span>
          последний — {formatDay(r.last.at, true)}
          {r.last.task_id !== null && !r.auto && (
            <>
              {" · "}
              <Link to={`/tasks/${r.last.task_id}`} className="text-brand hover:underline">
                открыть
              </Link>
            </>
          )}
        </span>
      )}
      {r.last?.wait && <span className="text-attention-ink">{r.last.wait}</span>}
    </div>
  );
}

/** The latest summary of the day the ИИ-ГИП wrote (it changes nothing, so it goes by itself). */
export function DigestPanel({ data }: { data: AiRoutines }) {
  const d = data.digest;
  return (
    <Panel title="Сводка дня" meta={d && <span className="text-body-sm text-ink-2">{formatDay(d.at, true)}</span>}>
      {!d ? (
        <p className="text-body-sm text-ink-2">Сводки ещё не было: ИИ-ГИП пишет её каждый вечер.</p>
      ) : d.text ? (
        <p className="text-body-sm whitespace-pre-line text-ink">{d.text}</p>
      ) : (
        <Notice tone="attention" title="Сводка ждёт">
          {d.wait} ИИ-ГИП попробует снова через четверть часа.
        </Notice>
      )}
    </Panel>
  );
}
