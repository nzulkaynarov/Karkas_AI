import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Mic, X } from "lucide-react";
import { type FormEvent, useCallback, useId, useRef, useState } from "react";

import { Badge, Button, Checkbox, Input, Sheet, Textarea, cn, type Tone } from "@/components/ui";
import { api } from "@/lib/api";
import { isNetworkError, newClientId, outboxAvailable, queueIssue } from "@/lib/outbox";
import { useRoomLabel } from "@/lib/rooms";
import { useDictation } from "@/lib/useDictation";
import type { IssueDetail, IssueLocation, IssueParty, IssueStatus, IssueSummary } from "@/types/api";

export const ISSUE_STATUS_LABEL: Record<IssueStatus, string> = {
  open: "Открыто",
  proposed: "Предложение на решении",
  fixed: "Устранено, ждёт проверки",
  resolved: "Решено",
  rejected: "Отклонено",
};

export const ISSUE_STATUS_STYLE: Record<IssueStatus, string> = {
  open: "text-attention-ink",
  proposed: "text-brand",
  fixed: "text-brand-strong",
  resolved: "text-ok-ink",
  rejected: "text-ink-2",
};

const ISSUE_STATUS_TONE: Record<IssueStatus, Tone> = {
  open: "info",
  proposed: "attention",
  fixed: "info",
  resolved: "ok",
  rejected: "neutral",
};

/** The state of an issue as a badge: a word, a tone and its icon. */
export function IssueStatusMark({ issue }: { issue: Pick<IssueSummary, "status"> }) {
  return <Badge variant={ISSUE_STATUS_TONE[issue.status]}>{ISSUE_STATUS_LABEL[issue.status]}</Badge>;
}

/** Pin colours on plans: open = orange, proposal = blue (distinct in lightness too). */
export const ISSUE_PIN_COLOR: Record<IssueStatus, string> = {
  open: "var(--color-attention-ink)",
  proposed: "var(--color-brand)",
  fixed: "var(--color-brand-deep)",
  resolved: "var(--color-ok)",
  rejected: "var(--color-ink-3)",
};

export function isActiveIssue(issue: IssueSummary): boolean {
  return issue.status === "open" || issue.status === "proposed" || issue.status === "fixed";
}

export function describeLocation(
  location: IssueLocation,
  roomLabel: (num: number) => string = (num) => `пом. ${num}`,
): string {
  const parts: string[] = [];
  if (location.room_num != null) parts.push(roomLabel(location.room_num));
  if (location.element_mark) parts.push(location.element_mark);
  if (location.sheet_file) parts.push(`лист ${location.sheet_file}`);
  return parts.join(" · ") || "без привязки к месту";
}

export function formatWhen(iso: string): string {
  const date = new Date(iso);
  const now = new Date();
  const sameDay = date.toDateString() === now.toDateString();
  if (sameDay) {
    return date.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit" });
}

export function useIssueParties() {
  return useQuery({ queryKey: ["issue-parties"], queryFn: api.listIssueParties, staleTime: 10 * 60_000 });
}

/** Single-choice chips for "whose move is it". */
export function PartyPicker({
  value,
  onChange,
  parties,
  label = "Кому передать ход",
}: {
  value: string;
  onChange: (key: string) => void;
  parties: IssueParty[];
  label?: string;
}) {
  const groupId = useId();
  return (
    <fieldset className="space-y-2">
      <legend id={groupId} className="text-body-sm font-semibold text-ink">
        {label}
      </legend>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-labelledby={groupId}>
        {parties.map((party) => {
          const active = party.key === value;
          return (
            <button
              key={party.key}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onChange(party.key)}
              className={cn(
                "min-h-control rounded-full px-4 text-body-sm font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-1",
                active
                  ? "bg-brand text-on-brand"
                  : "border border-line-strong bg-surface text-ink hover:bg-sunken",
              )}
            >
              {party.label}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

/** Photo/file picker with removable thumbnails; opens the camera on phones. */
export function AttachmentPicker({
  files,
  onChange,
}: {
  files: File[];
  onChange: (files: File[]) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const cameraRef = useRef<HTMLInputElement>(null);
  // Touch devices get a direct camera button; desktops keep the file picker only.
  const touch = typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse)").matches;
  const add = (list: FileList | null) => {
    const picked = Array.from(list ?? []);
    if (picked.length) onChange([...files, ...picked]);
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {files.map((file, idx) => (
          <div
            key={`${file.name}-${idx}`}
            className="flex min-h-control items-center gap-2 rounded-md border border-line bg-sunken py-1 pl-3 pr-1 text-body-sm"
          >
            <span className="max-w-45 truncate">{file.name}</span>
            <button
              type="button"
              aria-label={`Убрать файл ${file.name}`}
              onClick={() => onChange(files.filter((_, i) => i !== idx))}
              className="rounded-sm p-2 text-ink-3 hover:bg-line focus-visible:ring-2 focus-visible:ring-brand"
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
      <input
        ref={inputRef}
        type="file"
        accept="image/*,application/pdf,audio/*"
        multiple
        className="sr-only"
        aria-label="Добавить фото или файл"
        onChange={(e) => {
          add(e.target.files);
          e.target.value = "";
        }}
      />
      <input
        ref={cameraRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="sr-only"
        aria-label="Снять фото камерой"
        tabIndex={-1}
        onChange={(e) => {
          add(e.target.files);
          e.target.value = "";
        }}
      />
      <div className="flex flex-wrap gap-2">
        {touch && (
          <Button type="button" variant="secondary" className="min-h-control" onClick={() => cameraRef.current?.click()}>
            <Camera className="size-4" />
            Снять фото
          </Button>
        )}
        <Button type="button" variant="secondary" className="min-h-control" onClick={() => inputRef.current?.click()}>
          {!touch && <Camera className="size-4" />}
          {touch ? "Из галереи или файл" : "Фото или файл"}
        </Button>
      </div>
    </div>
  );
}

/** "Новое замечание" side sheet; pre-filled with the place it was opened from. */
export function NewIssueSheet({
  open,
  onClose,
  location,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  location?: Partial<IssueLocation>;
  onCreated?: (issue: IssueDetail) => void;
}) {
  const qc = useQueryClient();
  const roomLabel = useRoomLabel();
  const partiesQ = useIssueParties();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [ball, setBall] = useState("role:gip");
  const [files, setFiles] = useState<File[]>([]);
  const [blocksWork, setBlocksWork] = useState(false);
  const titleId = useId();
  const descId = useId();

  const appendPhrase = useCallback(
    (phrase: string) => setDescription((prev) => (prev ? `${prev} ${phrase}` : phrase)),
    [],
  );
  const dictation = useDictation(appendPhrase);

  // One id per submission: a retry (or the offline outbox) never creates a duplicate.
  const [clientId, setClientId] = useState(newClientId);

  const createMut = useMutation({
    // Run even when the browser reports offline: the failure is what routes it to the outbox.
    networkMode: "always",
    mutationFn: async (): Promise<{ issue: IssueDetail | null }> => {
      const payload = {
        title: title.trim() || description.trim().slice(0, 80),
        description,
        ball,
        location,
        files,
        blocksWork,
        clientId,
      };
      try {
        return { issue: await api.createIssue(payload) };
      } catch (err) {
        if (!isNetworkError(err) || !outboxAvailable()) throw err;
        await queueIssue({ ...payload, createdAt: new Date().toISOString() });
        return { issue: null };
      }
    },
    onSuccess: ({ issue }) => {
      setTitle("");
      setDescription("");
      setFiles([]);
      setBlocksWork(false);
      setClientId(newClientId());
      if (issue) {
        void qc.invalidateQueries({ queryKey: ["issues"] });
        void qc.invalidateQueries({ queryKey: ["rfcs"] });
        onCreated?.(issue);
      }
      onClose();
    },
  });

  const placeLabel = location ? describeLocation({ ...EMPTY_LOCATION, ...location }, roomLabel) : null;
  const canSubmit = (title.trim() || description.trim()).length > 0 && !createMut.isPending;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (canSubmit) createMut.mutate();
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title="Новое замечание"
      subtitle={placeLabel ? `Место: ${placeLabel}` : "Место можно не указывать"}
    >
      <form className="space-y-6" onSubmit={submit}>
        <div className="space-y-2">
          <label htmlFor={titleId} className="text-body-sm font-semibold text-ink">
            Коротко, что не так
          </label>
          <Input
            id={titleId}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Например: фартук кухни упирается в низ окна"
          />
        </div>
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor={descId} className="text-body-sm font-semibold text-ink">
              Подробности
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
            id={descId}
            rows={4}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Размеры в мм, что видно на месте, что требуется от смежников"
          />
        </div>
        <AttachmentPicker files={files} onChange={setFiles} />
        {partiesQ.data && <PartyPicker value={ball} onChange={setBall} parties={partiesQ.data} />}
        <label className="flex cursor-pointer items-start gap-3">
          <Checkbox checked={blocksWork} onCheckedChange={(v) => setBlocksWork(v === true)} />
          <span className="flex flex-col gap-1">
            <span className="text-body-sm font-semibold text-ink">Это мешает продолжать работу</span>
            <span className="text-body-sm text-ink-2">Ответственный получит уведомление с этой пометкой</span>
          </span>
        </label>
        {createMut.isError && (
          <p role="alert" className="rounded-md bg-danger-tint p-3 text-body-sm text-danger-ink">
            Не удалось отправить: {createMut.error.message}
          </p>
        )}
        <Button type="submit" className="w-full min-h-12" loading={createMut.isPending} disabled={!canSubmit}>
          Отправить
        </Button>
        {outboxAvailable() && (
          <p className="text-center text-caption text-ink-2">
            Без связи замечание сохранится на этом устройстве и уйдёт, когда появится сеть.
          </p>
        )}
      </form>
    </Sheet>
  );
}

export const EMPTY_LOCATION: IssueLocation = {
  room_num: null,
  element_mark: null,
  plan_x_mm: null,
  plan_y_mm: null,
  sheet_pkg: null,
  sheet_file: null,
  sheet_page: null,
  sheet_x: null,
  sheet_y: null,
};
