import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import { useId, useState } from "react";
import { Link } from "react-router-dom";

import { BaseGeometryConfirmDialog } from "@/components/BaseGeometryConfirmDialog";
import { formatWhen } from "@/components/issues";
import {
  PROPOSAL_STATUS_LABEL,
  ProposalForm,
  isOpenProposal,
  openingKind,
} from "@/components/proposals";
import { Button, Card, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { useIsPhone } from "@/lib/useIsPhone";
import type { IssueDetail, IssueProposal } from "@/types/api";

function ValueBox({ title, lines, tone }: { title: string; lines: string[]; tone: "before" | "after" }) {
  return (
    <div
      className={
        tone === "before"
          ? "rounded-lg border border-stone-200 bg-stone-50 p-4"
          : "rounded-lg border-2 border-slate-900 bg-white p-4"
      }
    >
      <p className="text-xs font-bold uppercase tracking-wide text-stone-600">{title}</p>
      {lines.map((line) => (
        <p key={line} className="text-lg font-bold text-stone-900">
          {line}
        </p>
      ))}
    </div>
  );
}

/** "Предложение: было → станет", its consequences and the ГИП's decision. */
export function ProposalSection({ issue }: { issue: IssueDetail }) {
  const { user } = useAuth();
  const [proposing, setProposing] = useState(false);
  const canWrite = hasRole(user, "foreman");
  const latest = issue.proposals[0];
  const history = issue.proposals.slice(1);
  const mark = issue.location.element_mark;
  const sectionQ = useQuery({
    queryKey: ["eh-section"],
    queryFn: api.getEhSection,
    enabled: Boolean(mark) && canWrite,
  });
  const record = sectionQ.data?.opening_records.find((r) => r.mark === mark) ?? null;
  const active = issue.status === "open" || issue.status === "proposed";
  const canPropose =
    canWrite && active && record !== null && !issue.proposals.some(isOpenProposal);

  if (!latest && !canPropose) return null;

  return (
    <div className="space-y-3">
      {latest && <ProposalCard issue={issue} proposal={latest} />}
      {canPropose &&
        record &&
        (proposing ? (
          <Card className="space-y-3 p-5">
            <h2 className="text-lg font-bold text-stone-900">
              Предложить изменение: {openingKind(record).toLowerCase()} {record.mark}
            </h2>
            <ProposalForm
              record={record}
              issueId={issue.id}
              onCancel={() => setProposing(false)}
              onDone={() => setProposing(false)}
            />
          </Card>
        ) : (
          <Button variant="outline" className="min-h-[44px]" onClick={() => setProposing(true)}>
            {latest ? "Предложить другой вариант" : `Предложить изменение ${record.mark}`}
          </Button>
        ))}
      {history.length > 0 && (
        <details className="rounded-lg border border-stone-200 bg-white px-4 py-2 text-sm">
          <summary className="min-h-[36px] cursor-pointer py-2 font-semibold text-stone-800">
            Предыдущие предложения: {history.length}
          </summary>
          <ul className="space-y-1 pb-2 text-stone-700">
            {history.map((p) => (
              <li key={p.id}>
                {p.element_mark}:{" "}
                {p.changes.map((c) => `${c.label} ${c.before} → ${c.after}`).join("; ")} —{" "}
                {PROPOSAL_STATUS_LABEL[p.status]} ({p.author_name}, {formatWhen(p.created_at)})
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function ProposalCard({ issue, proposal }: { issue: IssueDetail; proposal: IssueProposal }) {
  const { user } = useAuth();
  const qc = useQueryClient();
  const noteId = useId();
  const [note, setNote] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const isGip = hasRole(user, "gip");
  const phone = useIsPhone();
  const kind = proposal.element_mark.startsWith("Д") ? "дверь" : "окно";

  const decideMut = useMutation({
    mutationFn: (decision: "accept" | "return" | "reject") =>
      api.decideProposal(issue.id, proposal.id, {
        decision,
        note,
        confirm_base_geometry: decision === "accept",
      }),
    onSuccess: (updated) => {
      qc.setQueryData(["issues", issue.id], updated);
      void qc.invalidateQueries({ queryKey: ["issues"], exact: true });
      void qc.invalidateQueries({ queryKey: ["jobs"] });
      setConfirmOpen(false);
      setNote("");
    },
  });

  const before = proposal.changes.map((c) => `${c.label} ${Math.round(c.before)} мм`);
  const after = proposal.changes.map((c) => `${c.label} ${Math.round(c.after)} мм`);

  return (
    <Card className="space-y-4 p-5" aria-label="Предложение">
      <div>
        <h2 className="text-lg font-bold text-stone-900">
          Предложение: изменить {kind} {proposal.element_mark}
        </h2>
        <p className="text-sm text-stone-600">
          Подготовил {proposal.author_name} · {formatWhen(proposal.created_at)}
          {proposal.status === "pending" && ". Ничего не записано, пока ГИП не принял."}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <ValueBox title="Было" lines={before} tone="before" />
        <ValueBox title="Станет" lines={after} tone="after" />
      </div>
      {proposal.note && <p className="whitespace-pre-line text-[15px] text-stone-900">{proposal.note}</p>}

      {proposal.status === "pending" && (
        <div className="space-y-2">
          <h3 className="text-sm font-bold uppercase tracking-wide text-stone-600">
            Что изменится, если принять
          </h3>
          <ul className="list-disc space-y-1 pl-5 text-sm text-stone-800">
            {proposal.impacts.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <Link
            to={`${phone ? "/plan" : "/model"}?issue=${issue.id}`}
            className="inline-flex min-h-[44px] items-center text-sm font-semibold underline"
          >
            {phone ? "Показать на плане" : "Показать в модели"}
          </Link>
          {proposal.red_zone_note && (
            <p className="flex gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {proposal.red_zone_note}
            </p>
          )}
        </div>
      )}

      {proposal.status === "pending" &&
        (isGip ? (
          <div className="space-y-3 border-t border-stone-200 pt-4">
            <div className="space-y-1">
              <label htmlFor={noteId} className="text-sm font-semibold text-stone-900">
                Комментарий к решению (не обязательно)
              </label>
              <Textarea id={noteId} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button className="min-h-[44px]" onClick={() => setConfirmOpen(true)}>
                Принять и обновить документы
              </Button>
              <Button
                variant="outline"
                className="min-h-[44px]"
                loading={decideMut.isPending && decideMut.variables === "return"}
                onClick={() => decideMut.mutate("return")}
              >
                Вернуть на доработку
              </Button>
              <Button
                variant="outline"
                className="min-h-[44px]"
                loading={decideMut.isPending && decideMut.variables === "reject"}
                onClick={() => decideMut.mutate("reject")}
              >
                Отклонить
              </Button>
            </div>
            {decideMut.isError && (
              <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">
                Не удалось: {decideMut.error.message}
              </p>
            )}
          </div>
        ) : (
          <p className="rounded-lg bg-stone-100 p-3 text-sm text-stone-800">Ждёт решения ГИПа.</p>
        ))}

      {proposal.status === "applying" && (
        <p className="flex items-center gap-2 rounded-lg bg-blue-50 p-3 text-sm text-blue-900" role="status">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          Принято. Идёт пересборка модели и документов — это занимает несколько минут.
        </p>
      )}
      {proposal.status === "applied" && (
        <p className="flex gap-2 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900" role="status">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          Принято{proposal.decided_by ? `: ${proposal.decided_by}` : ""}. Документы перевыпущены:{" "}
          {issue.resolved_versions.join(", ") || "—"}.
        </p>
      )}
      {proposal.status === "failed" && (
        <div role="alert" className="space-y-1 rounded-lg bg-red-50 p-3 text-sm text-red-900">
          <p className="font-semibold">
            Пересборка не удалась. Модель и документы остались в прежнем состоянии.
          </p>
          {proposal.error && (
            <details>
              <summary className="cursor-pointer">Подробности</summary>
              <p className="mt-1 whitespace-pre-line font-mono text-xs">{proposal.error}</p>
            </details>
          )}
        </div>
      )}
      {(proposal.status === "returned" || proposal.status === "rejected") && (
        <p className="rounded-lg bg-stone-100 p-3 text-sm text-stone-800">
          {proposal.status === "returned" ? "Возвращено на доработку" : "Отклонено"}
          {proposal.decided_by ? `: ${proposal.decided_by}` : ""}.
        </p>
      )}

      <BaseGeometryConfirmDialog
        open={confirmOpen}
        actionLabel={`Принять предложение по ${proposal.element_mark} и пересобрать модель и документы`}
        loading={decideMut.isPending && decideMut.variables === "accept"}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => decideMut.mutate("accept")}
      />
    </Card>
  );
}
