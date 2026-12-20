import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, MapPin, Mic } from "lucide-react";
import { type FormEvent, useCallback, useId, useState } from "react";
import { Link, useParams } from "react-router-dom";

import {
  AttachmentPicker,
  ISSUE_STATUS_LABEL,
  PartyPicker,
  describeLocation,
  formatWhen,
  isActiveIssue,
  useIssueParties,
} from "@/components/issues";
import { isOpenProposal } from "@/components/proposals";
import { useIsPhone } from "@/lib/useIsPhone";
import { ProposalSection } from "@/components/ProposalPanel";
import { Button, Card, Textarea, cn } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useDictation } from "@/lib/useDictation";
import type { IssueDetail, IssueEvent, IssueStatus } from "@/types/api";

const STEPS = ["Замечание", "Обсуждение", "Предложение", "Решение", "Новая версия"] as const;

function currentStep(issue: IssueDetail): number {
  const latest = issue.proposals[0];
  if (latest?.status === "applied") return STEPS.length; // every step done
  if (latest?.status === "applying") return 4;
  if (latest?.status === "pending") return 3;
  if (issue.status === "resolved" || issue.status === "rejected") {
    return issue.resolved_versions.length > 0 ? 4 : 3;
  }
  if (latest) return 2; // returned / rejected / failed: a proposal needs another round
  return issue.events.some((e) => e.kind === "comment") ? 1 : 0;
}

export function IssuePage() {
  const { issueId } = useParams();
  const id = Number(issueId);
  const issueQ = useQuery({
    queryKey: ["issues", id],
    queryFn: () => api.getIssue(id),
    enabled: Number.isFinite(id),
    // While an accepted proposal is rebuilding, poll until the job reports back.
    refetchInterval: (query) =>
      query.state.data?.proposals[0]?.status === "applying" ? 3000 : false,
  });

  if (!Number.isFinite(id) || (issueQ.error instanceof ApiError && issueQ.error.status === 404)) {
    return (
      <Card className="space-y-3 p-8 text-center">
        <p className="text-ink-2">Такого замечания нет.</p>
        <Link to="/issues" className="font-semibold text-ink underline">
          К списку замечаний
        </Link>
      </Card>
    );
  }
  if (issueQ.isError) {
    return (
      <p role="alert" className="rounded-md bg-danger-tint p-3 text-body-sm text-danger-ink">
        Не удалось загрузить замечание: {issueQ.error.message}
      </p>
    );
  }
  if (!issueQ.data) return <p className="text-body-sm text-ink-3">Загрузка…</p>;
  return <IssueView issue={issueQ.data} />;
}

function IssueView({ issue }: { issue: IssueDetail }) {
  const step = currentStep(issue);
  const active = isActiveIssue(issue);
  const phone = useIsPhone();
  const planLink =
    issue.location.room_num != null || issue.location.element_mark
      ? `${phone ? "/plan" : "/model"}?issue=${issue.id}`
      : null;

  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <Link
          to="/issues"
          className="inline-flex min-h-control items-center gap-1 text-body-sm font-semibold text-ink-2 hover:text-ink"
        >
          <ArrowLeft className="size-4" /> Все замечания
        </Link>
        <h1 className="text-h1 font-bold leading-tight text-ink">
          {issue.number} {issue.title}
        </h1>
        <div className="flex flex-wrap items-center gap-2 text-body-sm">
          <span className="rounded-full border border-line-strong bg-surface px-3 py-1 font-semibold text-ink">
            {ISSUE_STATUS_LABEL[issue.status]}
          </span>
          {active && issue.ball && (
            <span
              className={cn(
                "rounded-full px-3 py-1 font-semibold",
                issue.ball_is_mine ? "bg-brand text-on-brand" : "bg-sunken text-ink",
              )}
            >
              {issue.ball_is_mine ? "Сейчас ваш ход" : `Ход: ${issue.ball.label}`}
            </span>
          )}
          {issue.red_zone && (
            <span className="rounded-full bg-danger-tint px-3 py-1 font-semibold text-danger-ink">
              Красная зона
            </span>
          )}
          <span className="text-ink-2">
            {describeLocation(issue.location)} · открыл {issue.author_name}
          </span>
        </div>
      </div>

      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-5" aria-label="Путь правки">
        {STEPS.map((label, idx) => (
          <li
            key={label}
            aria-current={idx === step ? "step" : undefined}
            className={cn(
              "rounded-md px-3 py-2 text-body-sm font-semibold",
              idx < step && "bg-ok-tint text-ok-ink",
              idx === step && "bg-brand text-on-brand",
              idx > step && "bg-sunken text-ink-2",
            )}
          >
            {idx + 1} · {label}
          </li>
        ))}
      </ol>

      <div className="flex flex-wrap items-start gap-6">
        <div className="min-w-0 grow-999 shrink basis-140 space-y-6">
          <ProposalSection issue={issue} />
          <Card className="space-y-4 p-6">
            <h2 className="text-h2 font-bold text-ink">Обсуждение</h2>
            <ul className="space-y-4">
              {issue.events.map((event) => (
                <EventItem key={event.id} event={event} />
              ))}
            </ul>
            {active ? (
              <ReplyForm issue={issue} />
            ) : (
              <p className="text-body-sm text-ink-2">Замечание закрыто. Чтобы продолжить, откройте его снова.</p>
            )}
          </Card>
        </div>

        <aside className="min-w-0 flex-1 basis-75 space-y-4">
          <Card className="space-y-3 p-6">
            <h2 className="text-body font-bold text-ink">Место</h2>
            <p className="text-body-sm text-ink-2">{describeLocation(issue.location)}</p>
            {planLink && (
              <Link
                to={planLink}
                className="inline-flex min-h-control w-full items-center justify-center gap-2 rounded-md border border-line-strong text-body-sm font-semibold hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
              >
                <MapPin className="size-4" /> Показать на плане
              </Link>
            )}
          </Card>
          <Card className="space-y-2 p-6">
            <h2 className="text-body font-bold text-ink">Участники</h2>
            <ul className="space-y-1 text-body-sm text-ink-2">
              {issue.participants.map((p) => (
                <li key={p.key}>
                  {p.label}
                  {issue.ball?.key === p.key && active ? " — сейчас ход" : ""}
                </li>
              ))}
            </ul>
          </Card>
          <StatusActions issue={issue} />
        </aside>
      </div>
    </div>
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

function EventItem({ event }: { event: IssueEvent }) {
  const isMessage = event.kind === "comment" || event.kind === "created";
  const headline = eventHeadline(event);
  return (
    <li className="flex gap-3">
      <div
        aria-hidden="true"
        className="flex size-9 shrink-0 items-center justify-center rounded-full bg-line text-body-sm font-bold text-ink-2"
      >
        {event.author_name.slice(0, 1).toUpperCase()}
      </div>
      <div className="min-w-0 space-y-2">
        <p className="text-body-sm">
          <strong className="text-ink">{event.author_name}</strong>{" "}
          {headline && <span className="text-ink-2">{headline}</span>}
          <span className="text-ink-3"> · {formatWhen(event.created_at)}</span>
        </p>
        {event.body && (
          <p className={cn("whitespace-pre-line", isMessage ? "text-body-sm text-ink" : "text-body-sm text-ink-2")}>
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
                  className="inline-flex min-h-control items-center rounded-md border border-line-strong px-3 text-body-sm font-semibold underline"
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
  const fieldId = useId();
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
    <form onSubmit={submit} className="space-y-3 border-t border-line pt-4">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={fieldId} className="text-body-sm font-semibold text-ink">
          Ответить
        </label>
        {dictation.supported && (
          <Button
            type="button"
            size="sm"
            variant={dictation.listening ? "danger" : "secondary"}
            onClick={dictation.start}
          >
            <Mic className="size-4" />
            {dictation.listening ? "Слушаю…" : "Надиктовать"}
          </Button>
        )}
      </div>
      <Textarea
        id={fieldId}
        rows={3}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        placeholder="Ответ, уточнение или решение"
      />
      <AttachmentPicker files={files} onChange={setFiles} />
      {partiesQ.data && (
        <PartyPicker
          value={passTo}
          onChange={(key) => setPassTo(key === passTo ? "" : key)}
          parties={partiesQ.data}
          label={`Передать ход (сейчас: ${issue.ball?.label ?? "—"}). Не выбирать — ход останется`}
        />
      )}
      {sendMut.isError && (
        <p role="alert" className="rounded-md bg-danger-tint p-3 text-body-sm text-danger-ink">
          Не удалось отправить: {sendMut.error.message}
        </p>
      )}
      <Button type="submit" className="min-h-control" loading={sendMut.isPending} disabled={!canSend}>
        Отправить
      </Button>
    </form>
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
  const decidingProposal = issue.proposals.some(isOpenProposal);
  return (
    <Card className="space-y-2 p-6">
      <h2 className="text-body font-bold text-ink">Состояние</h2>
      {decidingProposal ? (
        <p className="text-body-sm text-ink-2">Решение принимается по предложению.</p>
      ) : active ? (
        <>
          <Button
            variant="secondary"
            className="min-h-control w-full"
            loading={mut.isPending && mut.variables === "resolved"}
            onClick={() => mut.mutate("resolved")}
          >
            Закрыть как решённое
          </Button>
          <Button
            variant="secondary"
            className="min-h-control w-full"
            loading={mut.isPending && mut.variables === "rejected"}
            onClick={() => mut.mutate("rejected")}
          >
            Отклонить
          </Button>
        </>
      ) : (
        <Button
          variant="secondary"
          className="min-h-control w-full"
          loading={mut.isPending}
          onClick={() => mut.mutate("open")}
        >
          Открыть снова
        </Button>
      )}
      {mut.isError && (
        <p role="alert" className="text-body-sm text-danger-ink">
          Не удалось изменить: {mut.error.message}
        </p>
      )}
    </Card>
  );
}
