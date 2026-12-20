import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Button, Checkbox, Field, Input, Notice, Select, Sheet, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import type { TaskDetail } from "@/types/api";

// How it came from the participant: the archive keeps it with the record.
export const RECEIVED_VIA = [
  ["telegram", "Telegram"],
  ["whatsapp", "WhatsApp"],
  ["email", "Почта"],
  ["paper", "На бумаге"],
  ["phone", "По телефону"],
  ["meeting", "На встрече"],
] as const;

type Kind = "result" | "inputs" | "question";

// The local calendar day (toISOString would give yesterday's date east of Greenwich at night).
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

/** «Внести за участника»: a result, receipt of inputs or a question, entered on their behalf. */
export function ProxyEntrySheet({
  task,
  open,
  onClose,
  onDone,
}: {
  task: TaskDetail;
  open: boolean;
  onClose: () => void;
  onDone: (t: TaskDetail) => void;
}) {
  const inputsOpen = task.inputs.length > 0 && !task.inputs_confirmed_at;
  const [kind, setKind] = useState<Kind>(inputsOpen ? "inputs" : "result");
  const [via, setVia] = useState("telegram");
  const [on, setOn] = useState(today());
  const [body, setBody] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [madeBy, setMadeBy] = useState(task.assignee.label);
  const [final, setFinal] = useState(false);
  const who = task.assignee.label;
  const enterM = useMutation({
    mutationFn: () =>
      api.enterFor(task.id, { kind, receivedVia: via, receivedOn: on, body, files, finalConfirmed: final, madeBy }),
    onSuccess: (t) => {
      setBody("");
      setFiles([]);
      setFinal(false);
      onDone(t);
      onClose();
    },
  });
  const ready =
    kind === "inputs" ? true : kind === "question" ? body.trim().length > 0 : files.length > 0 && final && madeBy.trim();

  return (
    <Sheet open={open} onClose={onClose} title="Внести за участника" description={`Задание «${task.title}»`}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready) enterM.mutate();
        }}
      >
        <Notice tone="info" title={`${who} не работает в портале`}>
          Запись появится от его имени с пометкой, что внесли вы.
        </Notice>
        <Field label="Что вносим" htmlFor="proxy-kind">
          <Select id="proxy-kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
            <option value="result">Результат задания</option>
            {inputsOpen && <option value="inputs">Подтверждение, что исходные получены</option>}
            <option value="question">Вопрос исполнителя</option>
          </Select>
        </Field>
        {kind === "result" && (
          <>
            <Field label="Файлы от участника" htmlFor="proxy-files" hint="Исходный документ участника прикладывается всегда.">
              <Input id="proxy-files" type="file" multiple onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
            </Field>
            <Field label="Кто сделал" htmlFor="proxy-made-by">
              <Input id="proxy-made-by" value={madeBy} onChange={(e) => setMadeBy(e.target.value)} />
            </Field>
          </>
        )}
        {kind !== "inputs" && (
          <Field label={kind === "question" ? "Вопрос участника" : "Что в этой версии"} htmlFor="proxy-body">
            <Textarea id="proxy-body" rows={3} value={body} onChange={(e) => setBody(e.target.value)} />
          </Field>
        )}
        {kind === "inputs" && (
          <p className="text-body-sm text-ink">
            Участник подтверждает, что получил исходные в текущих версиях:{" "}
            {task.inputs.map((i) => `${i.label}${i.version ? ` ${i.version}` : ""}`).join(", ")}.
          </p>
        )}
        <div className="flex flex-wrap items-start gap-3">
          <Field label="Как получено" htmlFor="proxy-via" className="min-w-40 flex-1">
            <Select id="proxy-via" value={via} onChange={(e) => setVia(e.target.value)}>
              {RECEIVED_VIA.map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Когда" htmlFor="proxy-on" className="min-w-30 flex-1">
            <Input id="proxy-on" type="date" max={today()} value={on} onChange={(e) => setOn(e.target.value)} />
          </Field>
        </div>
        {kind === "result" && (
          <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
            <Checkbox checked={final} onCheckedChange={(v) => setFinal(v === true)} />
            <span>Участник подтвердил, что это окончательный вариант</span>
          </label>
        )}
        <p className="text-body-sm text-ink-2">В архиве останется: чьё это, кто внёс, когда и как получено.</p>
        {enterM.isError && (
          <Notice tone="danger" title="Не внесено">
            {enterM.error.message}
          </Notice>
        )}
        <div className="flex flex-wrap justify-end gap-3">
          <Button type="button" variant="secondary" onClick={onClose}>
            Отмена
          </Button>
          <Button type="submit" disabled={!ready} loading={enterM.isPending}>
            Внести от имени участника
          </Button>
        </div>
      </form>
    </Sheet>
  );
}
