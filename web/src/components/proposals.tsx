import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { Sparkles } from "lucide-react";

import { Button, Input, Textarea, cn } from "@/components/ui";
import { api } from "@/lib/api";
import type { EhOpeningItem, IssueProposal, IssueSummary, ProposalStatus } from "@/types/api";

export const PROPOSAL_STATUS_LABEL: Record<ProposalStatus, string> = {
  pending: "ждёт решения",
  returned: "возвращено на доработку",
  rejected: "отклонено",
  applying: "принято, идёт пересборка",
  applied: "принято, документы перевыпущены",
  failed: "пересборка не удалась",
};

export function openingKind(record: Pick<EhOpeningItem, "element_name" | "mark">): string {
  const name = record.element_name ?? "";
  if (name.includes("Window") || record.mark.startsWith("О")) return "Окно";
  if (name.includes("Door") || record.mark.startsWith("Д")) return "Дверь";
  return "Проём";
}

/** Plain-language source of an opening's dimensions. */
export function provenanceLabel(status: string): string {
  if (status === "замер") return "Замер на объекте";
  if (status === "решение") return "Решение ГИПа";
  return "Предварительно, без замера";
}

export function isOpenProposal(p: IssueProposal): boolean {
  return p.status === "pending" || p.status === "applying";
}

type Field = "width_mm" | "height_mm" | "sill_mm";
const FIELDS: { key: Field; label: string; min: number }[] = [
  { key: "width_mm", label: "Ширина, мм", min: 1 },
  { key: "height_mm", label: "Высота, мм", min: 1 },
  { key: "sill_mm", label: "Низ от пола, мм", min: 0 },
];

/**
 * "Предложить изменение" for one opening. Creates nothing in the model: the proposal is
 * attached to an issue (an existing one or a new one) and waits for the ГИП's decision.
 */
export function ProposalForm({
  record,
  issueId,
  elementIssues = [],
  onDone,
  onCancel,
}: {
  record: EhOpeningItem;
  /** Bind to this issue; otherwise the user picks one of `elementIssues` or a new one. */
  issueId?: number;
  elementIssues?: IssueSummary[];
  onDone: (issueId: number) => void;
  onCancel: () => void;
}) {
  const qc = useQueryClient();
  const formId = useId();
  const [values, setValues] = useState<Record<Field, string>>({
    width_mm: String(Math.round(record.width_mm)),
    height_mm: String(Math.round(record.height_mm)),
    sill_mm: String(Math.round(record.sill_mm)),
  });
  const [note, setNote] = useState("");
  const [target, setTarget] = useState<string>(
    issueId != null ? String(issueId) : elementIssues[0] ? String(elementIssues[0].id) : "new",
  );
  const [newTitle, setNewTitle] = useState("");
  const [assistNote, setAssistNote] = useState("");

  const assist = useMutation({
    mutationFn: () => api.assistProposal(issueId as number),
    onSuccess: (draft) => {
      if (draft.element_mark !== record.mark) {
        setAssistNote(`Помощник считает, что замечание про ${draft.element_mark}, а не про ${record.mark}.`);
        return;
      }
      setValues((v) => {
        const next = { ...v };
        for (const { key } of FIELDS) if (draft[key] != null) next[key] = String(Math.round(draft[key]));
        return next;
      });
      setAssistNote(
        draft.source === "llm"
          ? "Заполнено помощником по тексту замечания. Проверьте размеры перед отправкой."
          : "Заполнено по тексту замечания (без языковой модели). Проверьте размеры перед отправкой.",
      );
    },
  });

  const parsed = Object.fromEntries(
    FIELDS.map(({ key }) => [key, Number(values[key].replace(",", "."))]),
  ) as Record<Field, number>;
  const errors = Object.fromEntries(
    FIELDS.map(({ key, min }) => [
      key,
      values[key].trim() === "" || !Number.isFinite(parsed[key]) || parsed[key] < min
        ? min > 0
          ? "Нужно число больше нуля"
          : "Нужно число не меньше нуля"
        : "",
    ]),
  ) as Record<Field, string>;
  const current: Record<Field, number> = {
    width_mm: Math.round(record.width_mm),
    height_mm: Math.round(record.height_mm),
    sill_mm: Math.round(record.sill_mm),
  };
  const changed = FIELDS.filter(({ key }) => !errors[key] && Math.round(parsed[key]) !== current[key]);
  const hasErrors = FIELDS.some(({ key }) => errors[key]);
  const needsTitle = target === "new" && !newTitle.trim();

  const mut = useMutation({
    mutationFn: async () => {
      let id = Number(target);
      if (target === "new") {
        const created = await api.createIssue({
          title: newTitle.trim(),
          location: { room_num: record.room_nums[0] ?? null, element_mark: record.mark },
        });
        id = created.id;
      }
      const payload: Parameters<typeof api.createProposal>[1] = { element_mark: record.mark, note };
      for (const { key } of changed) payload[key] = parsed[key];
      return api.createProposal(id, payload);
    },
    onSuccess: (issue) => {
      qc.setQueryData(["issues", issue.id], issue);
      void qc.invalidateQueries({ queryKey: ["issues"], exact: true });
      onDone(issue.id);
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!hasErrors && changed.length > 0 && !needsTitle) mut.mutate();
  }

  return (
    <form onSubmit={submit} className="space-y-4" aria-label={`Предложение по ${record.mark}`}>
      <p className="text-body-sm text-ink-2">
        Модель не меняется, пока ГИП не примет предложение.
      </p>
      {issueId != null && (
        <div className="space-y-1">
          <Button
            type="button"
            variant="secondary"
            disabled={assist.isPending}
            onClick={() => {
              setAssistNote("");
              assist.mutate();
            }}
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            {assist.isPending ? "Помощник читает замечание…" : "Заполнить по тексту замечания"}
          </Button>
          {(assistNote || assist.isError) && (
            <p role="status" className="text-body-sm text-ink-2">
              {assist.isError ? assist.error.message : assistNote}
            </p>
          )}
        </div>
      )}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {FIELDS.map(({ key, label, min }) => (
          <div key={key} className="space-y-1">
            <label htmlFor={`${formId}-${key}`} className="text-body-sm font-semibold text-ink">
              {label}
            </label>
            <Input
              id={`${formId}-${key}`}
              inputMode="numeric"
              type="number"
              min={min}
              value={values[key]}
              aria-invalid={Boolean(errors[key])}
              aria-describedby={`${formId}-${key}-hint`}
              onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))}
            />
            <p
              id={`${formId}-${key}-hint`}
              className={cn("text-caption", errors[key] ? "text-danger-ink" : "text-ink-3")}
            >
              {errors[key] || `сейчас ${current[key]}`}
            </p>
          </div>
        ))}
      </div>

      {issueId == null && (
        <div className="space-y-1">
          <label htmlFor={`${formId}-target`} className="text-body-sm font-semibold text-ink">
            К какому замечанию
          </label>
          <select
            id={`${formId}-target`}
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            className="min-h-control w-full rounded-md border border-line-strong bg-surface px-3 text-body-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          >
            {elementIssues.map((i) => (
              <option key={i.id} value={i.id}>
                {i.number} {i.title}
              </option>
            ))}
            <option value="new">Новое замечание</option>
          </select>
          {target === "new" && (
            <Input
              aria-label="Название нового замечания"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder={`Например: ${record.mark} — опустить низ окна`}
            />
          )}
        </div>
      )}

      <div className="space-y-1">
        <label htmlFor={`${formId}-note`} className="text-body-sm font-semibold text-ink">
          Почему
        </label>
        <Textarea
          id={`${formId}-note`}
          rows={3}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Чем вызвано изменение, на что повлияет на объекте"
        />
      </div>

      {changed.length === 0 && !hasErrors && (
        <p className="text-body-sm text-ink-2">Измените хотя бы один размер.</p>
      )}
      {mut.isError && (
        <p role="alert" className="rounded-md bg-danger-tint p-3 text-body-sm text-danger-ink">
          Не удалось отправить: {mut.error.message}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          className="min-h-control"
          loading={mut.isPending}
          disabled={hasErrors || changed.length === 0 || needsTitle}
        >
          Отправить на решение
        </Button>
        <Button type="button" variant="secondary" className="min-h-control" onClick={onCancel}>
          Отмена
        </Button>
      </div>
    </form>
  );
}
