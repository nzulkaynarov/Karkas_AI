import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Mic, X } from "lucide-react";
import { type FormEvent, useCallback, useId, useRef, useState } from "react";

import { Button, Input, Sheet, Textarea, cn } from "@/components/ui";
import { api } from "@/lib/api";
import { isNetworkError, newClientId, outboxAvailable, queueIssue } from "@/lib/outbox";
import { useRoomLabel } from "@/lib/rooms";
import { useDictation } from "@/lib/useDictation";
import type { IssueDetail, IssueLocation, IssueParty, IssueStatus, IssueSummary } from "@/types/api";

export const ISSUE_STATUS_LABEL: Record<IssueStatus, string> = {
  open: "Открыто",
  proposed: "Предложение на решении",
  resolved: "Решено",
  rejected: "Отклонено",
};

export const ISSUE_STATUS_STYLE: Record<IssueStatus, string> = {
  open: "text-orange-800",
  proposed: "text-blue-800",
  resolved: "text-emerald-800",
  rejected: "text-stone-600",
};

/** Pin colours on plans: open = orange, proposal = blue (distinct in lightness too). */
export const ISSUE_PIN_COLOR: Record<IssueStatus, string> = {
  open: "#c2410c",
  proposed: "#1d4ed8",
  resolved: "#047857",
  rejected: "#78716c",
};

export function isActiveIssue(issue: IssueSummary): boolean {
  return issue.status === "open" || issue.status === "proposed";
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
      <legend id={groupId} className="text-sm font-semibold text-stone-900">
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
                "min-h-[44px] rounded-full px-4 text-sm font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-1",
                active
                  ? "bg-slate-900 text-white"
                  : "border border-stone-300 bg-white text-stone-800 hover:bg-stone-100",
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
            className="flex min-h-[44px] items-center gap-2 rounded-lg border border-stone-200 bg-stone-50 py-1 pl-3 pr-1 text-sm"
          >
            <span className="max-w-[180px] truncate">{file.name}</span>
            <button
              type="button"
              aria-label={`Убрать файл ${file.name}`}
              onClick={() => onChange(files.filter((_, i) => i !== idx))}
              className="rounded-md p-2 text-stone-500 hover:bg-stone-200 focus-visible:ring-2 focus-visible:ring-slate-900"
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
          <Button type="button" variant="outline" className="min-h-[44px]" onClick={() => cameraRef.current?.click()}>
            <Camera className="size-4" />
            Снять фото
          </Button>
        )}
        <Button type="button" variant="outline" className="min-h-[44px]" onClick={() => inputRef.current?.click()}>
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
      <form className="space-y-5" onSubmit={submit}>
        <div className="space-y-1.5">
          <label htmlFor={titleId} className="text-sm font-semibold text-stone-900">
            Коротко, что не так
          </label>
          <Input
            id={titleId}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Например: фартук кухни упирается в низ окна"
          />
        </div>
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor={descId} className="text-sm font-semibold text-stone-900">
              Подробности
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
            id={descId}
            rows={4}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Размеры в мм, что видно на месте, что требуется от смежников"
          />
        </div>
        <AttachmentPicker files={files} onChange={setFiles} />
        {partiesQ.data && <PartyPicker value={ball} onChange={setBall} parties={partiesQ.data} />}
        {createMut.isError && (
          <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">
            Не удалось отправить: {createMut.error.message}
          </p>
        )}
        <Button type="submit" className="w-full min-h-[48px]" loading={createMut.isPending} disabled={!canSubmit}>
          Отправить
        </Button>
        {outboxAvailable() && (
          <p className="text-center text-xs text-stone-600">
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
