import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Box, Mic } from "lucide-react";
import { type FormEvent, Fragment, type ReactNode, useCallback, useState } from "react";
import { Link, useParams } from "react-router-dom";

import {
  AttachmentPicker,
  ISSUE_STATUS_LABEL,
  IssueStatusMark,
  PartyPicker,
  describeLocation,
  formatWhen,
  isActiveIssue,
  useIssueParties,
} from "@/components/issues";
import { PageHeader } from "@/components/layout";
import {
  DecisionPanel,
  EffectPanel,
  ProposalChanges,
  ProposeAction,
  latestProposal,
  useProposalEffect,
} from "@/components/ProposalPanel";
import { isOpenProposal } from "@/components/proposals";
import {
  AI_NAME,
  Avatar,
  Badge,
  Button,
  Card,
  Checkbox,
  Field,
  Input,
  Notice,
  Num,
  Panel,
  Textarea,
  YourTurn,
  cn,
  formatDay,
  type Tone,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { domainName } from "@/lib/glossary";
import { useRoomLabel } from "@/lib/rooms";
import { useDictation } from "@/lib/useDictation";
import type { IssueDetail, IssueEvent, IssueProposal, IssueStatus } from "@/types/api";

export function IssuePage() {
  const { issueId } = useParams();
  const id = Number(issueId);
  const issueQ = useQuery({
    queryKey: ["issues", id],
    queryFn: () => api.getIssue(id),
    enabled: Number.isFinite(id),
    // Follow a rebuild after acceptance and the ИИ-ГИП while it prepares its summary.
    refetchInterval: (query) => {
      const latest = query.state.data?.proposals[0];
      return latest?.status === "applying" || latest?.ai_summary_working ? 3000 : false;
    },
  });

  if (!Number.isFinite(id) || (issueQ.error instanceof ApiError && issueQ.error.status === 404)) {
    return (
      <Card className="flex flex-col items-center gap-3 p-8 text-center">
        <p className="text-ink-2">Такого замечания нет.</p>
        <Link to="/issues" className="text-label text-brand hover:underline">
          К списку замечаний
        </Link>
      </Card>
    );
  }
  if (issueQ.isError) {
    return (
      <Notice tone="danger" title="Замечание не открылось">
        {issueQ.error.message}
      </Notice>
    );
  }
  if (!issueQ.data) return <p className="text-body-sm text-ink-2">Загрузка…</p>;
  return <IssueView issue={issueQ.data} />;
}

function IssueView({ issue }: { issue: IssueDetail }) {
  const active = isActiveIssue(issue);
  const proposal = latestProposal(issue);
  return (
    <>
      <nav aria-label="Путь" className="mb-2 text-body-sm text-ink-2">
        <Link to="/issues" className="hover:underline">
          Замечания
        </Link>{" "}
        / {issue.number}
      </nav>
      <PageHeader
        title={issue.title}
        actions={
          <>
            <IssueStatusMark issue={issue} />
            {active && issue.ball_is_mine && <YourTurn>Сейчас ваш ход</YourTurn>}
            {active && issue.ball && !issue.ball_is_mine && (
              <span className="text-body-sm text-ink-2">Ход: {issue.ball.label}</span>
            )}
          </>
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
        <div className="flex min-w-0 flex-col gap-6">
          <IssueCard issue={issue} proposal={proposal} />
          {/* On a phone the decision comes right after the proposal, not under the talk. */}
          {proposal && (
            <div className="lg:hidden">
              <DecisionPanel issue={issue} proposal={proposal} />
            </div>
          )}
          {proposal && isOpenProposal(proposal) && <EffectPanel issue={issue} proposal={proposal} />}
          <ProposeAction issue={issue} />
          <TalkPanel issue={issue} />
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          {proposal && (
            <div className="hidden lg:block">
              <DecisionPanel issue={issue} proposal={proposal} />
            </div>
          )}
          {proposal && <ElementPanel issue={issue} proposal={proposal} />}
          <DuePanel issue={issue} />
          <CoursePanel issue={issue} proposal={proposal} />
          {!(proposal && isOpenProposal(proposal)) && <StatusActions issue={issue} />}
        </div>
      </div>
    </>
  );
}

function IssueCard({ issue, proposal }: { issue: IssueDetail; proposal?: IssueProposal }) {
  const roomLabel = useRoomLabel();
  const planLink =
    issue.location.room_num != null || issue.location.element_mark
      ? `/model?tab=plan&issue=${issue.id}`
      : null;
  return (
    <Card className="flex flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={proposal ? "info" : "neutral"}>{proposal ? "Предложение изменить" : "Замечание"}</Badge>
        <Badge>{domainName(issue.origin_domain)}</Badge>
        {issue.red_zone && <Badge variant="attention">Нужна подпись инженера</Badge>}
        {issue.blocks_work && isActiveIssue(issue) && <Badge variant="danger">Мешает продолжать работу</Badge>}
        <span className="flex-1" />
        <span className="text-caption text-ink-3">
          {issue.number} · открыто {formatWhen(issue.created_at)}
        </span>
      </div>
      {proposal && <ProposalChanges proposal={proposal} />}
      {issue.description && <p className="whitespace-pre-line text-body text-ink">{issue.description}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <Avatar name={issue.author_name} />
        <div className="min-w-48 flex-1">
          <div className="text-label text-ink">{issue.author_name}</div>
          <div className="text-body-sm text-ink-2">{describeLocation(issue.location, roomLabel)}</div>
        </div>
        {planLink && (
          <Button asChild variant="quiet" size="sm">
            <Link to={planLink}>
              <Box aria-hidden="true" />
              Показать на модели
            </Link>
          </Button>
        )}
      </div>
    </Card>
  );
}

function ElementPanel({ issue, proposal }: { issue: IssueDetail; proposal: IssueProposal }) {
  const effectQ = useProposalEffect(issue, proposal);
  const e = effectQ.data;
  if (!e) return null;
  const rows: [string, ReactNode][] = [
    ["Элемент", e.element_label],
    ["Размер сейчас", <Num key="size" className="whitespace-normal">{e.size_now}</Num>],
    ["Откуда размер", e.size_source],
  ];
  return (
    <Panel title="Элемент">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-body-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-ink-2">{k}</dt>
            <dd className="text-ink">{v}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

type Step = { label: string; sub?: string; state: [Tone, string] };

/** «Ход замечания»: created → proposal → summary → decision → documents. */
function CoursePanel({ issue, proposal }: { issue: IssueDetail; proposal?: IssueProposal }) {
  const steps: Step[] = [
    { label: "Создано", sub: `${issue.author_name} · ${formatWhen(issue.created_at)}`, state: ["ok", "Готово"] },
  ];
  if (proposal) {
    steps.push({
      label: "Предложение «было → станет»",
      sub: `${proposal.author_name} · ${formatWhen(proposal.created_at)}`,
      state: ["ok", "Готово"],
    });
    steps.push({
      label: `Сводка ${AI_NAME}`,
      sub: proposal.ai_summary_wait && !proposal.ai_summary ? "ждёт шлюз моделей" : undefined,
      state: proposal.ai_summary
        ? ["ok", "Готово"]
        : proposal.ai_summary_working
          ? ["attention", "Идёт"]
          : ["neutral", "Нет"],
    });
    const decided = proposal.decided_by ? `${proposal.decided_by} · ${formatWhen(proposal.decided_at ?? "")}` : undefined;
    steps.push({
      label: "Решение ГИПа",
      sub: decided,
      state:
        proposal.status === "pending"
          ? ["attention", "Ждёт"]
          : proposal.status === "returned"
            ? ["neutral", "Возвращено"]
            : proposal.status === "rejected"
              ? ["neutral", "Отклонено"]
              : ["ok", "Принято"],
    });
    steps.push({
      label: "Документы пересобраны",
      sub: issue.resolved_versions.length ? issue.resolved_versions.join(", ") : undefined,
      state:
        proposal.status === "applied"
          ? ["ok", "Готово"]
          : proposal.status === "applying"
            ? ["attention", "Идёт"]
            : proposal.status === "failed"
              ? ["danger", "Не удалось"]
              : ["neutral", "Ждёт"],
    });
  } else {
    steps.push({
      label: "Решено или закрыто",
      state: isActiveIssue(issue) ? ["neutral", "Ждёт"] : ["ok", ISSUE_STATUS_LABEL[issue.status]],
    });
  }
  return (
    <Panel title="Ход замечания">
      <ol className="flex flex-col">
        {steps.map((s) => (
          <li key={s.label} className="flex items-center gap-3 border-b border-line py-3 last:border-b-0">
            <div className="min-w-0 flex-1">
              <div className="text-label text-ink">{s.label}</div>
              {s.sub && <div className="text-body-sm text-ink-2">{s.sub}</div>}
            </div>
            <Badge variant={s.state[0]} icon={s.state[0] === "neutral" ? false : undefined}>
              {s.state[1]}
            </Badge>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

function eventHeadline(event: IssueEvent): string {
  switch (event.kind) {
    case "created":
      return "открыл замечание";
    case "ball":
      return `передал ход: ${String(event.data.label ?? "")}`;
    case "status":
      return `изменил состояние: ${ISSUE_STATUS_LABEL[event.data.to as IssueStatus] ?? ""}`;
    case "proposal":
      return "подготовил предложение";
    case "decision":
      return event.data.decision === "accept"
        ? "принял предложение"
        : event.data.decision === "return"
          ? "вернул предложение на доработку"
          : "отклонил предложение";
    default:
      return "";
  }
}

function TalkPanel({ issue }: { issue: IssueDetail }) {
  return (
    <Panel title="Переписка">
      <ul className="flex flex-col gap-4">
        {issue.events.map((event) => (
          <EventItem key={event.id} event={event} />
        ))}
      </ul>
      {isActiveIssue(issue) ? (
        <ReplyForm issue={issue} />
      ) : (
        <p className="text-body-sm text-ink-2">Замечание закрыто. Чтобы продолжить, откройте его снова.</p>
      )}
    </Panel>
  );
}

function EventItem({ event }: { event: IssueEvent }) {
  const isMessage = event.kind === "comment" || event.kind === "created";
  const headline = eventHeadline(event);
  return (
    <li className="flex gap-3">
      <Avatar name={event.author_name} size="sm" />
      <div className="flex min-w-0 flex-col gap-2">
        <p className="text-body-sm">
          <span className="text-label text-ink">{event.author_name}</span>{" "}
          {headline && <span className="text-ink-2">{headline}</span>}
          <span className="text-ink-3"> · {formatWhen(event.created_at)}</span>
        </p>
        {event.body && (
          <p className={cn("whitespace-pre-line text-body-sm", isMessage ? "text-ink" : "text-ink-2")}>
            {event.body}
          </p>
        )}
        {event.attachments.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {event.attachments.map((att) =>
              att.content_type.startsWith("image/") ? (
                <a key={att.id} href={att.url} target="_blank" rel="noreferrer" className="block">
                  <img
                    src={att.url}
                    alt={att.original_name}
                    className="h-28 w-36 rounded-md border border-line object-cover"
                  />
                </a>
              ) : (
                <a
                  key={att.id}
                  href={att.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-h-control items-center rounded-md border border-line-strong px-3 text-body-sm text-brand hover:underline"
                >
                  {att.original_name}
                </a>
              ),
            )}
          </div>
        )}
      </div>
    </li>
  );
}

function ReplyForm({ issue }: { issue: IssueDetail }) {
  const qc = useQueryClient();
  const partiesQ = useIssueParties();
  const [body, setBody] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [passTo, setPassTo] = useState<string>("");
  const appendPhrase = useCallback(
    (phrase: string) => setBody((prev) => (prev ? `${prev} ${phrase}` : phrase)),
    [],
  );
  const dictation = useDictation(appendPhrase);

  const sendMut = useMutation({
    mutationFn: () => api.commentIssue(issue.id, { body, passBallTo: passTo || undefined, files }),
    onSuccess: (updated) => {
      qc.setQueryData(["issues", issue.id], updated);
      void qc.invalidateQueries({ queryKey: ["issues"], exact: true });
      setBody("");
      setFiles([]);
      setPassTo("");
    },
  });

  const canSend = (body.trim().length > 0 || files.length > 0) && !sendMut.isPending;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (canSend) sendMut.mutate();
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3 border-t border-line pt-4">
      <Field label="Ответить" htmlFor="issue-reply">
        <Textarea
          id="issue-reply"
          rows={3}
          value={body}
          onChange={(e) => setBody(e.target.value)}
          placeholder="Напишите ответ или вопрос"
        />
      </Field>
      <div className="flex flex-wrap items-center gap-3">
        <AttachmentPicker files={files} onChange={setFiles} />
        {dictation.supported && (
          <Button
            type="button"
            size="sm"
            variant={dictation.listening ? "danger" : "secondary"}
            onClick={dictation.start}
          >
            <Mic aria-hidden="true" />
            {dictation.listening ? "Слушаю…" : "Надиктовать"}
          </Button>
        )}
      </div>
      {partiesQ.data && (
        <PartyPicker
          value={passTo}
          onChange={(key) => setPassTo(key === passTo ? "" : key)}
          parties={partiesQ.data}
          label={`Передать ход (сейчас: ${issue.ball?.label ?? "—"}). Не выбирать — ход останется`}
        />
      )}
      {sendMut.isError && (
        <Notice tone="danger" title="Не отправлено">
          {sendMut.error.message}
        </Notice>
      )}
      <Button type="submit" className="w-fit" loading={sendMut.isPending} disabled={!canSend}>
        Отправить
      </Button>
    </form>
  );
}

function yesNo(v: boolean): string {
  return v ? "Да" : "Нет";
}

/** Э3: by when, and whether it touches the price or the schedule. */
function DuePanel({ issue }: { issue: IssueDetail }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [due, setDue] = useState(issue.due_date ?? "");
  const [price, setPrice] = useState(issue.affects_price);
  const [time, setTime] = useState(issue.affects_time);
  const mut = useMutation({
    mutationFn: () => api.updateIssue(issue.id, { due_date: due, affects_price: price, affects_time: time }),
    onSuccess: (updated) => {
      qc.setQueryData(["issues", issue.id], updated);
      void qc.invalidateQueries({ queryKey: ["issues"], exact: true });
      setEditing(false);
    },
  });
  if (editing) {
    return (
      <Panel title="Срок и влияние">
        <Field label="Срок решения" htmlFor="issue-due">
          <Input id="issue-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
        <label className="flex cursor-pointer items-center gap-3 text-body-sm text-ink">
          <Checkbox checked={price} onCheckedChange={(v) => setPrice(v === true)} />
          Влияет на цену
        </label>
        <label className="flex cursor-pointer items-center gap-3 text-body-sm text-ink">
          <Checkbox checked={time} onCheckedChange={(v) => setTime(v === true)} />
          Влияет на срок
        </label>
        {mut.isError && (
          <Notice tone="danger" title="Не сохранено">
            {mut.error.message}
          </Notice>
        )}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" loading={mut.isPending} onClick={() => mut.mutate()}>
            Сохранить
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setEditing(false)}>
            Отмена
          </Button>
        </div>
      </Panel>
    );
  }
  const rows: [string, ReactNode][] = [
    [
      "Срок решения",
      issue.due_date ? (
        <span className="inline-flex flex-wrap items-center gap-2">
          {formatDay(issue.due_date)}
          {issue.overdue && <Badge variant="danger">Просрочено</Badge>}
        </span>
      ) : (
        "не задан"
      ),
    ],
    ["Влияет на цену", yesNo(issue.affects_price)],
    ["Влияет на срок", yesNo(issue.affects_time)],
  ];
  return (
    <Panel title="Срок и влияние">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-body-sm">
        {rows.map(([k, v]) => (
          <Fragment key={k}>
            <dt className="text-ink-2">{k}</dt>
            <dd className="text-ink">{v}</dd>
          </Fragment>
        ))}
      </dl>
      <p className="text-body-sm text-ink-2">
        Закрывает автор или ведущий объекта. Исполнитель отмечает «Устранено, ждёт проверки».
      </p>
      {issue.can_close && isActiveIssue(issue) && (
        <Button size="sm" variant="secondary" className="w-fit" onClick={() => setEditing(true)}>
          Изменить
        </Button>
      )}
    </Panel>
  );
}

function StatusActions({ issue }: { issue: IssueDetail }) {
  const qc = useQueryClient();
  const mut = useMutation({
    mutationFn: (status: IssueStatus) => api.updateIssue(issue.id, { status }),
    onSuccess: (updated) => {
      qc.setQueryData(["issues", issue.id], updated);
      void qc.invalidateQueries({ queryKey: ["issues"], exact: true });
    },
  });
  const active = isActiveIssue(issue);
  // Э2: whoever holds the move marks it fixed; the author or the lead closes it.
  const canFix = issue.status === "open" && issue.ball_is_mine && !issue.can_close;
  if (!issue.can_close && !canFix) return null;
  return (
    <Panel title="Состояние">
      {canFix ? (
        <Button
          block
          variant="secondary"
          loading={mut.isPending && mut.variables === "fixed"}
          onClick={() => mut.mutate("fixed")}
        >
          Устранено, передать на проверку
        </Button>
      ) : active ? (
        <>
          <Button
            block
            variant="secondary"
            loading={mut.isPending && mut.variables === "resolved"}
            onClick={() => mut.mutate("resolved")}
          >
            Закрыть как решённое
          </Button>
          <Button
            block
            variant="quiet"
            loading={mut.isPending && mut.variables === "rejected"}
            onClick={() => mut.mutate("rejected")}
          >
            Отклонить
          </Button>
        </>
      ) : (
        <Button block variant="secondary" loading={mut.isPending} onClick={() => mut.mutate("open")}>
          Открыть снова
        </Button>
      )}
      {mut.isError && (
        <Notice tone="danger" title="Не изменено">
          {mut.error.message}
        </Notice>
      )}
    </Panel>
  );
}
