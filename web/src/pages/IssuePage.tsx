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
        <p className="text-stone-700">Такого замечания нет.</p>
        <Link to="/issues" className="font-semibold text-slate-900 underline">
          К списку замечаний
        </Link>
      </Card>
    );
  }
  if (issueQ.isError) {
    return (
      <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">
        Не удалось загрузить замечание: {issueQ.error.message}
      </p>
    );
  }
  if (!issueQ.data) return <p className="text-sm text-stone-500">Загрузка…</p>;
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
    <div className="space-y-5">
      <div className="space-y-2">
        <Link
          to="/issues"
          className="inline-flex min-h-[44px] items-center gap-1 text-sm font-semibold text-stone-700 hover:text-stone-900"
        >
          <ArrowLeft className="size-4" /> Все замечания
        </Link>
        <h1 className="text-2xl font-bold leading-tight text-stone-900">
          {issue.number} {issue.title}
        </h1>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="rounded-full border border-stone-300 bg-white px-3 py-1 font-semibold text-stone-800">
            {ISSUE_STATUS_LABEL[issue.status]}
          </span>
          {active && issue.ball && (
            <span
              className={cn(
                "rounded-full px-3 py-1 font-semibold",
                issue.ball_is_mine ? "bg-slate-900 text-white" : "bg-stone-100 text-stone-800",
              )}
            >
              {issue.ball_is_mine ? "Сейчас ваш ход" : `Ход: ${issue.ball.label}`}
            </span>
          )}
          {issue.red_zone && (
            <span className="rounded-full bg-red-50 px-3 py-1 font-semibold text-red-800">
              Красная зона
            </span>
          )}
          <span className="text-stone-600">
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
              "rounded-lg px-3 py-2 text-sm font-semibold",
              idx < step && "bg-emerald-50 text-emerald-900",
              idx === step && "bg-slate-900 text-white",
              idx > step && "bg-stone-100 text-stone-600",
            )}
          >
            {idx + 1} · {label}
          </li>
        ))}
      </ol>

      <div className="flex flex-wrap items-start gap-5">
        <div className="min-w-0 flex-[999_1_560px] space-y-5">
          <ProposalSection issue={issue} />
          <Card className="space-y-4 p-5">
            <h2 className="text-lg font-bold text-stone-900">Обсуждение</h2>
            <ul className="space-y-4">
              {issue.events.map((event) => (
                <EventItem key={event.id} event={event} />
              ))}
            </ul>
            {active ? (
              <ReplyForm issue={issue} />
            ) : (
              <p className="text-sm text-stone-600">Замечание закрыто. Чтобы продолжить, откройте его снова.</p>
            )}
          </Card>
        </div>

        <aside className="min-w-0 flex-[1_1_300px] space-y-4">
          <Card className="space-y-3 p-5">
            <h2 className="text-base font-bold text-stone-900">Место</h2>
            <p className="text-sm text-stone-700">{describeLocation(issue.location)}</p>
            {planLink && (
              <Link
                to={planLink}
                className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg border border-stone-300 text-sm font-semibold hover:bg-stone-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
              >
                <MapPin className="size-4" /> Показать на плане
              </Link>
            )}
          </Card>
          <Card className="space-y-2 p-5">
            <h2 className="text-base font-bold text-stone-900">Участники</h2>
            <ul className="space-y-1 text-sm text-stone-700">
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
        className="flex size-9 shrink-0 items-center justify-center rounded-full bg-stone-200 text-sm font-bold text-stone-700"
      >
        {event.author_name.slice(0, 1).toUpperCase()}
      </div>
      <div className="min-w-0 space-y-1.5">
        <p className="text-sm">
          <strong className="text-stone-900">{event.author_name}</strong>{" "}
          {headline && <span className="text-stone-600">{headline}</span>}
          <span className="text-stone-500"> · {formatWhen(event.created_at)}</span>
        </p>
        {event.body && (
          <p className={cn("whitespace-pre-line", isMessage ? "text-[15px] text-stone-900" : "text-sm text-stone-700")}>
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
                    className="h-28 w-36 rounded-lg border border-stone-200 object-cover"
                  />
                </a>
              ) : (
                <a
                  key={att.id}
                  href={att.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-h-[44px] items-center rounded-lg border border-stone-300 px-3 text-sm font-semibold underline"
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
    <form onSubmit={submit} className="space-y-3 border-t border-stone-200 pt-4">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={fieldId} className="text-sm font-semibold text-stone-900">
          Ответить
        </label>
        {dictation.supported && (
          <Button
            type="button"
            size="sm"
            variant={dictation.listening ? "destructive" : "outline"}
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
        <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">
          Не удалось отправить: {sendMut.error.message}
        </p>
      )}
      <Button type="submit" className="min-h-[44px]" loading={sendMut.isPending} disabled={!canSend}>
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
    <Card className="space-y-2 p-5">
      <h2 className="text-base font-bold text-stone-900">Состояние</h2>
      {decidingProposal ? (
        <p className="text-sm text-stone-700">Решение принимается по предложению.</p>
      ) : active ? (
        <>
          <Button
            variant="outline"
            className="min-h-[44px] w-full"
            loading={mut.isPending && mut.variables === "resolved"}
            onClick={() => mut.mutate("resolved")}
          >
            Закрыть как решённое
          </Button>
          <Button
            variant="outline"
            className="min-h-[44px] w-full"
            loading={mut.isPending && mut.variables === "rejected"}
            onClick={() => mut.mutate("rejected")}
          >
            Отклонить
          </Button>
        </>
      ) : (
        <Button
          variant="outline"
          className="min-h-[44px] w-full"
          loading={mut.isPending}
          onClick={() => mut.mutate("open")}
        >
          Открыть снова
        </Button>
      )}
      {mut.isError && (
        <p role="alert" className="text-sm text-red-800">
          Не удалось изменить: {mut.error.message}
        </p>
      )}
    </Card>
  );
}
