import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PenLine, RotateCw } from "lucide-react";
import { useState } from "react";

import { formatWhen } from "@/components/issues";
import {
  PROPOSAL_STATUS_LABEL,
  ProposalForm,
  isOpenProposal,
  openingKind,
} from "@/components/proposals";
import {
  AI_NAME,
  Badge,
  BeforeAfter,
  Button,
  Checkbox,
  Dialog,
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
  formatUsd,
  type RuleState,
} from "@/components/ui";
import { AccuracyNote } from "@/components/Accuracy";
import { AtComputer } from "@/components/AtComputer";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { useIsPhone } from "@/lib/useIsPhone";
import type { IssueDetail, IssueProposal, ProposalEffect } from "@/types/api";

/** The newest proposal of an issue: the one a decision is about. */
export function latestProposal(issue: IssueDetail): IssueProposal | undefined {
  return issue.proposals[0];
}

function kindOf(proposal: IssueProposal): string {
  return openingKind({ element_name: null, mark: proposal.element_mark }).toLowerCase();
}

export function useProposalEffect(issue: IssueDetail, proposal: IssueProposal | undefined) {
  return useQuery({
    queryKey: ["proposal-effect", issue.id, proposal?.id],
    queryFn: () => api.getProposalEffect(issue.id, proposal!.id),
    enabled: Boolean(proposal && isOpenProposal(proposal)),
    staleTime: 30_000,
  });
}

function useIssueUpdate(issueId: number) {
  const qc = useQueryClient();
  return (updated: IssueDetail) => {
    qc.setQueryData(["issues", issueId], updated);
    void qc.invalidateQueries({ queryKey: ["issues"], exact: true });
  };
}

/** «Было → станет» of the proposal, in the issue's main card. */
export function ProposalChanges({ proposal }: { proposal: IssueProposal }) {
  return (
    <div className="flex flex-col gap-3">
      {proposal.changes.map((c) => (
        <BeforeAfter
          key={c.field}
          what={`${c.label} ${kindOf(proposal) === "дверь" ? "двери" : "окна"} ${proposal.element_mark}`}
          before={`${Math.round(c.before)} мм`}
          after={`${Math.round(c.after)} мм`}
        />
      ))}
      {proposal.note && <p className="whitespace-pre-line text-body text-ink">{proposal.note}</p>}
      <p className="text-body-sm text-ink-2">
        Предложил {proposal.author_name} · {formatWhen(proposal.created_at)} ·{" "}
        {PROPOSAL_STATUS_LABEL[proposal.status]}
      </p>
    </div>
  );
}

function packagesWord(n: number): string {
  const ten = n % 10;
  const hundred = n % 100;
  if (ten === 1 && hundred !== 11) return "пакет";
  if (ten >= 2 && ten <= 4 && (hundred < 12 || hundred > 14)) return "пакета";
  return "пакетов";
}

function signedUsd(value: number | null): string {
  if (value === null) return "не посчитано";
  if (value === 0) return "± 0 $";
  return `${value > 0 ? "+" : "−"} ${formatUsd(Math.abs(value))}`;
}

/** «Что изменится»: the trial recalculation and the ИИ-ГИП's summary of it. */
export function EffectPanel({ issue, proposal }: { issue: IssueDetail; proposal: IssueProposal }) {
  const effectQ = useProposalEffect(issue, proposal);
  const effect = effectQ.data;
  return (
    <Panel title="Что изменится" meta={<OriginMark kind="code">Посчитано расчётом</OriginMark>}>
      {effectQ.isError && (
        <Notice tone="danger" title="Расчёт не выполнен">
          {effectQ.error.message}
        </Notice>
      )}
      {!effect && !effectQ.isError && <p className="text-body-sm text-ink-2">Пробный пересчёт…</p>}
      {effect && <EffectTable effect={effect} />}
      {effect && <AccuracyNote />}
      <AiSummary issue={issue} proposal={proposal} />
    </Panel>
  );
}

function EffectTable({ effect }: { effect: ProposalEffect }) {
  return (
    <>
      <div className="overflow-x-auto">
        <Table className="min-w-140">
          <THead>
            <TR>
              <TH>Что затронуто</TH>
              <TH>Раздел</TH>
              <TH>Что произойдёт</TH>
            </TR>
          </THead>
          <TBody>
            {effect.rows.map((r) => (
              <TR key={r.what}>
                <TD className="text-body-sm">{r.what}</TD>
                <TD className="text-body-sm">{r.domain}</TD>
                <TD className="text-body-sm">
                  {r.needs_signature ? (
                    <Badge variant="attention" icon={PenLine}>
                      {r.effect}
                    </Badge>
                  ) : (
                    r.effect
                  )}
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </div>
      <div className="grid gap-6 sm:grid-cols-3">
        <KeyFigure
          label="Смета"
          value={signedUsd(effect.budget_delta_usd)}
          hint={
            effect.budget_delta_with_reserve_usd !== null && effect.budget_delta_usd !== 0
              ? `${effect.budget_basis}; с резервом ${signedUsd(effect.budget_delta_with_reserve_usd)}`
              : effect.budget_basis
          }
        />
        <KeyFigure
          label="Срок"
          value={effect.schedule_days === null ? "—" : `+ ${effect.schedule_days} дн.`}
          hint={effect.schedule_note}
        />
        <KeyFigure
          label="Выданные документы"
          value={`${effect.packages.length} ${packagesWord(effect.packages.length)}`}
          hint={
            effect.packages_issued > 0
              ? `нужно выдать заново: ${effect.packages_issued}`
              : "выйдут новыми черновиками"
          }
        />
      </div>
    </>
  );
}

function AiSummary({ issue, proposal }: { issue: IssueDetail; proposal: IssueProposal }) {
  const { user } = useAuth();
  const onDone = useIssueUpdate(issue.id);
  const retryM = useMutation({
    mutationFn: () => api.retryProposalSummary(issue.id, proposal.id),
    onSuccess: onDone,
  });
  const canRetry = hasRole(user, "foreman") && proposal.status === "pending";
  return (
    <div className="flex flex-col gap-2 rounded-md bg-ground px-4 py-3" aria-label={`Сводка ${AI_NAME}`}>
      <OriginMark kind="ai">Сводка {AI_NAME}</OriginMark>
      {proposal.ai_summary ? (
        <p className="whitespace-pre-line text-body-sm text-ink">{proposal.ai_summary}</p>
      ) : proposal.ai_summary_working ? (
        <p className="text-body-sm text-ink-2">{AI_NAME} готовит сводку по расчёту и переписке…</p>
      ) : proposal.ai_summary_wait ? (
        <div className="flex flex-wrap items-center gap-3">
          <p className="min-w-60 flex-1 text-body-sm text-ink-2">{proposal.ai_summary_wait}</p>
          {canRetry && (
            <Button size="sm" variant="secondary" loading={retryM.isPending} onClick={() => retryM.mutate()}>
              <RotateCw aria-hidden="true" />
              Повторить
            </Button>
          )}
        </div>
      ) : (
        <p className="text-body-sm text-ink-2">Сводки нет.</p>
      )}
      <p className="text-caption text-ink-3">
        {AI_NAME} объясняет расчёт и ничего не меняет: решение за ГИПом.
      </p>
    </div>
  );
}

/** The ГИП's decision: the rule row, then accept (with a confirmation), return or reject. */
export function DecisionPanel({ issue, proposal }: { issue: IssueDetail; proposal: IssueProposal }) {
  const { user } = useAuth();
  const isGip = hasRole(user, "gip");
  const qc = useQueryClient();
  const onDone = useIssueUpdate(issue.id);
  const effectQ = useProposalEffect(issue, proposal);
  const [open, setOpen] = useState(false);
  const [checked, setChecked] = useState(false);
  const [engineer, setEngineer] = useState(false);
  const [why, setWhy] = useState<"return" | "reject" | null>(null);
  const [note, setNote] = useState("");
  const phone = useIsPhone();
  const needsSignature =
    Boolean(proposal.red_zone_note) || (effectQ.data?.rows.some((r) => r.needs_signature) ?? false);

  const decideM = useMutation({
    mutationFn: (decision: "accept" | "return" | "reject") =>
      api.decideProposal(issue.id, proposal.id, {
        decision,
        note,
        confirm_base_geometry: decision === "accept",
      }),
    onSuccess: (updated) => {
      onDone(updated);
      void qc.invalidateQueries({ queryKey: ["jobs"] });
      setOpen(false);
      setWhy(null);
      setNote("");
    },
  });

  const pending = proposal.status === "pending";
  const code: [RuleState, string] = effectQ.data
    ? ["ok", "Затронутое посчитано"]
    : effectQ.isError
      ? ["bad", "Расчёт не выполнен"]
      : pending
        ? ["wait", "Считает"]
        : ["ok", "Посчитано"];
  const ai: [RuleState, string] = proposal.ai_summary
    ? ["ok", "Сводка готова"]
    : proposal.ai_summary_working
      ? ["wait", "Готовит сводку"]
      : ["off", "Сводки нет"];
  const human: [RuleState, string] =
    proposal.status === "applying" || proposal.status === "applied"
      ? ["ok", `Принял ${proposal.decided_by ?? "ГИП"}`]
      : proposal.status === "returned"
        ? ["off", "Возвращено"]
        : proposal.status === "rejected"
          ? ["off", "Отклонено"]
          : proposal.status === "failed"
            ? ["bad", "Пересборка не удалась"]
            : needsSignature
              ? ["wait", "Нужна подпись инженера"]
              : ["wait", "Решение за ГИПом"];
  const sizes = proposal.changes.map((c) => `${c.label} станет ${Math.round(c.after)} мм`).join(", ");
  const kind = kindOf(proposal);

  return (
    <Panel title="Решение" className={pending ? "border-attention" : undefined}>
      <RuleRow code={code} ai={ai} human={human} />
      {pending &&
        (isGip ? (
          <>
            <p className="text-body-sm text-ink-2">
              {needsSignature
                ? "Проём в стене: принимайте после подписи конструктора по перемычке или если стена не несущая."
                : "После принятия модель, документы и смета пересоберутся новой версией."}
            </p>
            {phone ? (
              <AtComputer
                className="flex flex-col gap-3"
                what="Принятие размера"
                why="Модель и документы пересоберутся новой версией: сверьте размеры на большом экране."
              />
            ) : (
              <Button block onClick={() => setOpen(true)}>
                Принять и пересобрать документы
              </Button>
            )}
            {why === null ? (
              <>
                <Button block variant="secondary" onClick={() => setWhy("return")}>
                  Вернуть на доработку
                </Button>
                <Button block variant="quiet" onClick={() => setWhy("reject")}>
                  Отклонить
                </Button>
              </>
            ) : (
              <form
                className="flex flex-col gap-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  decideM.mutate(why);
                }}
              >
                <Field label={why === "return" ? "Что доработать" : "Почему отклонить"} htmlFor="proposal-why">
                  <Textarea id="proposal-why" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
                </Field>
                <div className="flex gap-3">
                  <Button
                    type="submit"
                    variant="secondary"
                    disabled={!note.trim()}
                    loading={decideM.isPending && decideM.variables === why}
                  >
                    {why === "return" ? "Вернуть" : "Отклонить"}
                  </Button>
                  <Button type="button" variant="quiet" onClick={() => setWhy(null)}>
                    Отмена
                  </Button>
                </div>
              </form>
            )}
          </>
        ) : (
          <p className="text-body-sm text-ink-2">Решение принимает ГИП. Вопросы — в переписке ниже.</p>
        ))}
      {proposal.status === "applying" && (
        <Notice tone="info" title="Принято: идёт пересборка">
          Модель, проект Pascal и документы пересобираются — это несколько минут.
        </Notice>
      )}
      {proposal.status === "applied" && (
        <Notice tone="ok" title="Принято, документы пересобраны">
          Новые версии: {issue.resolved_versions.join(", ") || "—"}.
        </Notice>
      )}
      {proposal.status === "failed" && (
        <Notice tone="danger" title="Пересборка не удалась">
          Модель и документы остались прежними.
          {proposal.error && (
            <details className="mt-1">
              <summary className="cursor-pointer">Подробности</summary>
              <p className="mt-1 whitespace-pre-line font-mono text-caption">{proposal.error}</p>
            </details>
          )}
        </Notice>
      )}
      {decideM.isError && (
        <Notice tone="danger" title="Решение не записано">
          {decideM.error.message}
        </Notice>
      )}

      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={`Принять изменение: ${kind} ${proposal.element_mark}?`}
      >
        <div className="flex flex-col gap-4">
          <p className="text-body text-ink">
            {sizes[0]?.toUpperCase()}
            {sizes.slice(1)}. Нельзя отменить: изменятся обмеры дома, пересоберутся модель, чертежи,
            ведомости и смета.
            {effectQ.data?.budget_delta_usd ? ` Смета: ${signedUsd(effectQ.data.budget_delta_usd)}.` : ""}
          </p>
          {needsSignature && (
            <Notice tone="attention" title="Нужна подпись инженера">
              {proposal.red_zone_note || "Проём в стене: перемычку подтверждает конструктор."}
            </Notice>
          )}
          <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
            <Checkbox checked={checked} onCheckedChange={(v) => setChecked(v === true)} />
            <span>Я проверил размер и последствия</span>
          </label>
          {needsSignature && (
            <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
              <Checkbox checked={engineer} onCheckedChange={(v) => setEngineer(v === true)} />
              <span>Конструктор подтвердил проём, или стена не несущая</span>
            </label>
          )}
          <div className="flex flex-wrap justify-end gap-3">
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Отмена
            </Button>
            <Button
              disabled={!checked || (needsSignature && !engineer)}
              loading={decideM.isPending && decideM.variables === "accept"}
              onClick={() => decideM.mutate("accept")}
            >
              Да, принять изменение
            </Button>
          </div>
        </div>
      </Dialog>
    </Panel>
  );
}

/** «Предложить изменение» for the issue's element, and earlier proposals. */
export function ProposeAction({ issue }: { issue: IssueDetail }) {
  const { user } = useAuth();
  const [proposing, setProposing] = useState(false);
  const canWrite = hasRole(user, "foreman");
  const mark = issue.location.element_mark;
  const sectionQ = useQuery({
    queryKey: ["eh-section"],
    queryFn: api.getEhSection,
    enabled: Boolean(mark) && canWrite,
  });
  const record = sectionQ.data?.opening_records.find((r) => r.mark === mark) ?? null;
  const active = issue.status === "open" || issue.status === "proposed";
  const canPropose = canWrite && active && record !== null && !issue.proposals.some(isOpenProposal);
  const history = issue.proposals.slice(1);
  if (!canPropose && history.length === 0) return null;

  return (
    <div className="flex flex-col gap-3">
      {canPropose &&
        record &&
        (proposing ? (
          <Panel title={`Предложить изменение: ${openingKind(record).toLowerCase()} ${record.mark}`}>
            <ProposalForm
              record={record}
              issueId={issue.id}
              onCancel={() => setProposing(false)}
              onDone={() => setProposing(false)}
            />
          </Panel>
        ) : (
          <Button variant="secondary" className="w-fit" onClick={() => setProposing(true)}>
            {issue.proposals.length ? "Предложить другой вариант" : `Предложить изменение ${record.mark}`}
          </Button>
        ))}
      {history.length > 0 && (
        <details className="rounded-md border border-line bg-surface px-4 py-2 text-body-sm">
          <summary className="min-h-control-sm cursor-pointer py-2 text-label text-ink">
            Предыдущие предложения: {history.length}
          </summary>
          <ul className="flex flex-col gap-1 pb-2 text-ink-2">
            {history.map((p) => (
              <li key={p.id}>
                {p.element_mark}: {p.changes.map((c) => `${c.label} ${c.before} → ${c.after}`).join("; ")} —{" "}
                {PROPOSAL_STATUS_LABEL[p.status]} ({p.author_name}, {formatWhen(p.created_at)})
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
