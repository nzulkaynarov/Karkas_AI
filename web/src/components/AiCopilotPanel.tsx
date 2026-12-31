import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Mic,
  Paperclip,
  Send,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { Badge, Button, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { domainName } from "@/lib/glossary";
import { useRecorder } from "@/lib/useRecorder";
import { useIsPhone } from "@/lib/useIsPhone";
import type { AiChatMessage, AiKeptEdit, AiProposal, JobRecord } from "@/types/api";

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  proposals?: AiProposal[];
  meta?: string;
  link?: { to: string; label: string };
  /** The files a person attached to the question. */
  files?: string[];
  /** The edits this answer kept as returns: they wait for the ГИП. */
  returns?: AiKeptEdit[];
  notes?: string[];
}

const QUICK_PROMPTS = [
  "Сколько кабеля 3×2,5 нужно на дом и на какие линии?",
  "Что купить на электрику в первую очередь и на какую сумму?",
  "Какие пересечения разделов стоят сейчас?",
  "Что изменилось в последнем выпуске?",
];

/** What the server reads of an attached file (`services/attached.py`). */
const ACCEPTS =
  ".pdf,.docx,.pptx,.html,.xlsx,.xlsm,.csv,.txt,.md,.json," +
  ".png,.jpg,.jpeg,.webp,.heic,.heif,.gif,.bmp,.tif,.tiff," +
  ".ogg,.oga,.opus,.mp3,.m4a,.wav,.aac,.flac,.webm,.weba";

/** A talk's own id: what was attached stays with the talk on the server by it. */
function talkId() {
  const random = globalThis.crypto?.randomUUID?.();
  return random ?? `talk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** A small look at an attached photo; a kind the browser cannot draw keeps the clip. */
function Thumb({ file }: { file: File }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!file.type.startsWith("image/") || typeof URL.createObjectURL !== "function") return;
    const made = URL.createObjectURL(file);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);
  return url ? (
    <img src={url} alt="" className="size-6 rounded-sm object-cover" onError={() => setUrl("")} />
  ) : (
    <Paperclip className="size-3.5 text-ink-3" aria-hidden="true" />
  );
}

/** An answer's text: paragraphs, lists and bold, nothing else of a markup is taken. */
function Words({ text }: { text: string }) {
  const bold = (line: string) =>
    line.split(/\*\*(.+?)\*\*/g).map((piece, i) => (i % 2 ? <strong key={i}>{piece}</strong> : piece));
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) {
      blocks.push({ list: false, lines: [] });
      continue;
    }
    const item = /^([-•*]|\d+[.)])\s+/.exec(line);
    const last = blocks[blocks.length - 1];
    if (item) {
      if (last?.list) last.lines.push(line.slice(item[0].length));
      else blocks.push({ list: true, lines: [line.slice(item[0].length)] });
    } else if (last && !last.list && last.lines.length) {
      last.lines.push(line.replace(/^#+\s*/, ""));
    } else {
      blocks.push({ list: false, lines: [line.replace(/^#+\s*/, "")] });
    }
  }
  return (
    <div className="space-y-2 leading-relaxed">
      {blocks
        .filter((block) => block.lines.length)
        .map((block, i) =>
          block.list ? (
            <ul key={i} className="list-disc space-y-1 pl-5">
              {block.lines.map((line, j) => (
                <li key={j}>{bold(line)}</li>
              ))}
            </ul>
          ) : (
            <p key={i}>
              {block.lines.map((line, j) => (
                <span key={j}>
                  {j > 0 && <br />}
                  {bold(line)}
                </span>
              ))}
            </p>
          ),
        )}
    </div>
  );
}

/** An edit the ИИ-ГИП kept as a return: what it changes, and the ГИП's one button. */
function KeptEdit({ edit, onJobQueued }: { edit: AiKeptEdit; onJobQueued?: (job: JobRecord) => void }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const phone = useIsPhone();
  const canDecide = hasRole(user, "gip");
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["work-files"] });
    void qc.invalidateQueries({ queryKey: ["start"] });
  };
  const applyM = useMutation({
    mutationFn: () =>
      api.applyWorkReturn(edit.section, edit.number, { removeMissing: false, windows: false, taken: [] }),
    onSuccess: (job) => {
      onJobQueued?.(job);
      void qc.invalidateQueries({ queryKey: ["jobs"] });
      refresh();
    },
  });
  const dismissM = useMutation({
    mutationFn: () => api.dismissWorkReturn(edit.section, edit.number),
    onSuccess: refresh,
  });
  const failed = applyM.error ?? dismissM.error;

  return (
    <div className="rounded-lg border border-line bg-surface text-body-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
        <span className="text-label text-ink">
          {edit.title}: правка № {edit.number}
        </span>
        {applyM.isSuccess ? (
          <Badge variant="ok">Вносится</Badge>
        ) : dismissM.isSuccess ? (
          <Badge variant="neutral">Не внесено</Badge>
        ) : (
          <Badge variant="attention">Ждёт решения ГИП</Badge>
        )}
      </div>
      <div className="space-y-3 px-4 py-3">
        {edit.parts.map((part) => (
          <div key={part.key}>
            <h4 className="text-caption font-semibold text-ink-2">{part.title}</h4>
            <ul className="mt-1 list-disc space-y-1 pl-5 text-ink">
              {part.lines.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </div>
        ))}
        {edit.parts.length === 0 && <p className="text-ink-2">Разницы с таблицей нет.</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3">
        {applyM.isSuccess ? (
          <p role="status" className="text-ink">
            Правка вносится: ход работы виден вверху страницы.
          </p>
        ) : dismissM.isSuccess ? (
          <p role="status" className="text-ink-2">
            Оставлено без внесения. Файл правки сохранён.
          </p>
        ) : !canDecide || phone ? (
          <p className="text-ink-2">
            {canDecide ? "Внести правку можно за компьютером: " : "Таблица не изменена. Правку вносит ГИП: "}
            <Link to="/model?tab=files" className="text-brand underline">
              «Файлы для работы»
            </Link>
            .
          </p>
        ) : (
          <>
            <Button size="sm" loading={applyM.isPending} onClick={() => applyM.mutate()}>
              Внести и пересобрать
            </Button>
            <Button
              size="sm"
              variant="secondary"
              loading={dismissM.isPending}
              onClick={() => dismissM.mutate()}
            >
              Не вносить
            </Button>
            <Link to="/model?tab=files" className="text-caption text-brand underline">
              Открыть в «Файлах для работы»
            </Link>
          </>
        )}
        {failed && (
          <p role="alert" className="w-full text-danger-ink">
            {failed.message}
          </p>
        )}
      </div>
    </div>
  );
}

interface AiCopilotPanelProps {
  onJobQueued?: (job: JobRecord) => void;
  onDataChanged?: () => void;
}

export function AiCopilotPanel({ onJobQueued, onDataChanged }: AiCopilotPanelProps) {
  const [input, setInput] = useState("");
  const phone = useIsPhone();
  const [files, setFiles] = useState<File[]>([]);
  const [steps, setSteps] = useState<string[]>([]);
  const picker = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const talk = useRef(talkId());
  /** The files the talk holds on the server: the next question sees them too. */
  const [kept, setKept] = useState<string[]>([]);
  const [noMic, setNoMic] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([
    {
      role: "assistant",
      content:
        "Спросите про объект: точки, кабели, материалы и цены, план, пересечения, смету, выпуск. Попросите правку — «добавь розетку», «перенеси выключатель» — и я подготовлю её с разницей в закупке. В таблицу она попадёт, когда её внесёт ГИП. Вопрос можно сказать голосом. К нему можно приложить снимок прибора или шильдика, паспорт, таблицу, голосовую запись — скажу, подходит ли это к проекту.",
    },
  ]);

  const chatMut = useMutation({
    mutationFn: ({ msg, attached }: { msg: string; attached: File[] }) => {
      // The talk so far, with the edits each answer kept: a refinement replaces its own.
      const history: AiChatMessage[] = turns.slice(1).slice(-10).map((t) => ({
        role: t.role,
        content: t.content,
        returns: (t.returns ?? []).map((r) => r.number),
      }));
      return api.aiChat(msg, history, talk.current, attached, (step) =>
        setSteps((prev) => [...prev, step]),
      );
    },
    onSettled: () => setSteps([]),
    onSuccess: (res) => {
      const looked = res.looked ?? [];
      setKept(res.kept ?? []);
      setTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply,
          proposals: res.proposals,
          returns: res.returns ?? [],
          notes: res.notes ?? [],
          // What the answer rests on, in people's words: model names stay off the screen.
          meta: res.proposals.length
            ? "предлагает, сам ничего не менял"
            : looked.length
              ? `Смотрел: ${looked.join(", ")}.`
              : res.llm_used
                ? "отвечает"
                : "ответа нет",
        },
      ]);
      if (res.returns?.length) onDataChanged?.();
    },
    onError: (err) => {
      setTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          content: err instanceof Error ? err.message : String(err),
        },
      ]);
    },
  });

  // A size change is not applied from the talk: it becomes an issue the ГИП decides.
  const applyMut = useMutation({
    mutationFn: (id: string) => api.applyAiProposal(id),
    onError: (err: Error) => {
      setTurns((prev) => [
        ...prev,
        { role: "assistant", content: `Правка не применена: ${err.message}` },
      ]);
    },
    onSuccess: (res) => {
      setTurns((prev) =>
        prev.map((turn) => ({
          ...turn,
          proposals: turn.proposals?.map((p) =>
            p.proposal_id === res.proposal_id ? { ...p, applied: true } : p,
          ),
        })),
      );
      setTurns((prev) => [
        ...prev,
        res.issue_id
          ? {
              role: "assistant",
              content: res.message,
              link: { to: `/issues/${res.issue_id}`, label: "Открыть замечание" },
            }
          : { role: "assistant", content: `Применено: ${res.message}` },
      ]);
      if (res.job) {
        onJobQueued?.(res.job);
      }
      onDataChanged?.();
    },
  });

  function sendText(text: string) {
    const clean = text.trim() || (files.length ? "Разбери приложенный файл." : "");
    if (!clean || chatMut.isPending) return;
    setTurns((prev) => [...prev, { role: "user", content: clean, files: files.map((f) => f.name) }]);
    setInput("");
    chatMut.mutate({ msg: clean, attached: files });
    setFiles([]);
  }

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end" });
  }, [turns.length, steps.length]);

  const appendPhrase = useCallback(
    (phrase: string) => setInput((prev) => (prev ? `${prev} ${phrase}` : phrase)),
    [],
  );
  const voice = useRecorder(appendPhrase);
  // A page gets a microphone only by https: the portal says on which port it answers so.
  const statusQ = useQuery({ queryKey: ["ai-status"], queryFn: api.getAiStatus, enabled: noMic });
  const securePort = statusQ.data?.https_port;
  const secure =
    securePort && typeof window !== "undefined"
      ? `https://${window.location.hostname}:${securePort}${window.location.pathname}`
      : "";

  /** Files from the picker, the camera, the clipboard or dropped on the panel. */
  function addFiles(given: File[]) {
    const named = given.map((file) =>
      // a snapshot from the clipboard has no name of its own
      /^image\.\w+$/.test(file.name)
        ? new File([file], `снимок-${Date.now().toString(36)}.${file.name.split(".").pop()}`, { type: file.type })
        : file,
    );
    setFiles((prev) => [...prev, ...named.filter((f) => !prev.some((p) => p.name === f.name))]);
  }

  return (
    <div
      className="flex h-full min-h-0 flex-col"
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) e.preventDefault();
      }}
      onDrop={(e) => {
        if (!e.dataTransfer.files.length) return;
        e.preventDefault();
        addFiles(Array.from(e.dataTransfer.files));
      }}
    >
      <div className="flex-1 space-y-3 overflow-y-auto p-3">
        {turns.map((turn, idx) => (
          <div key={idx} className={turn.role === "user" ? "flex justify-end" : "space-y-2"}>
            <div
              className={
                turn.role === "user"
                  ? "max-w-[88%] rounded-lg rounded-br-sm bg-brand px-4 py-3 text-body-sm text-on-brand"
                  : "rounded-lg rounded-bl-sm border border-line bg-sunken px-4 py-3 text-body-sm text-ink"
              }
            >
              {turn.role === "user" ? (
                <p className="leading-relaxed">{turn.content}</p>
              ) : (
                <Words text={turn.content} />
              )}
              {turn.files?.map((name) => (
                <p key={name} className="mt-1 flex items-center gap-1 text-caption">
                  <Paperclip className="size-3.5" aria-hidden="true" />
                  {name}
                </p>
              ))}
              {turn.notes?.map((note) => (
                <p key={note} className="mt-2 text-caption text-attention-ink">
                  {note}
                </p>
              ))}
              {turn.link && (
                <Link to={turn.link.to} className="mt-1 inline-block text-body-sm text-brand underline">
                  {turn.link.label}
                </Link>
              )}
              {turn.meta && (
                <p className="mt-1 text-caption font-medium text-ink-3">{turn.meta}</p>
              )}
            </div>

            {turn.returns?.map((edit) => (
              <KeptEdit key={edit.number} edit={edit} onJobQueued={onJobQueued} />
            ))}

            {turn.proposals?.map((prop) => (
              <div
                key={prop.proposal_id}
                className="rounded-lg border border-ok-tint bg-ok-tint/60 p-3 text-caption"
              >
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-ok-ink">{prop.title}</span>
                  {prop.red_zone && (
                    <Badge variant="danger">
                      <AlertTriangle className="size-3" />
                      Красная зона
                    </Badge>
                  )}
                </div>
                <p className="mb-2 text-ink-2">{prop.summary_ru}</p>
                <div className="mb-2 overflow-hidden rounded-md border border-line bg-surface">
                  <table className="w-full text-left text-caption">
                    <thead className="bg-sunken text-ink-2">
                      <tr>
                        <th className="px-2 py-1">Поле</th>
                        <th className="px-2 py-1">Было</th>
                        <th className="px-2 py-1">Станет</th>
                      </tr>
                    </thead>
                    <tbody>
                      {prop.diffs.map((d, di) => (
                        <tr key={di} className="border-t border-line">
                          <td className="px-2 py-1 font-medium text-ink">
                            {d.target} · {d.field}
                          </td>
                          <td className="px-2 py-1 text-ink-3">{d.before}</td>
                          <td className="px-2 py-1 font-semibold text-ok-ink">{d.after}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="mb-2 flex flex-wrap gap-1">
                  {prop.affected_domains.map((dom) => (
                    <Badge key={dom} variant="info">
                      {domainName(dom)}
                    </Badge>
                  ))}
                </div>
                {prop.applied ? (
                  <div className="inline-flex items-center gap-2 font-semibold text-ok-ink">
                    <CheckCircle2 className="size-4" />
                    {prop.action_type === "update_opening" ? "Замечание создано" : "Применено"}
                  </div>
                ) : (
                  <Button
                    size="sm"
                    variant="primary"
                    className="w-full"
                    loading={applyMut.isPending}
                    onClick={() => applyMut.mutate(prop.proposal_id)}
                  >
                    <Sparkles className="size-3.5" />
                    {prop.action_type === "update_opening" ? "Создать замечание" : "Применить и обновить"}
                  </Button>
                )}
              </div>
            ))}
          </div>
        ))}
        {chatMut.isPending && (
          <div
            role="status"
            className="rounded-lg rounded-bl-sm border border-line bg-sunken px-4 py-3 text-body-sm text-ink-2"
          >
            {steps.length === 0 ? (
              <p>Читаю вопрос…</p>
            ) : (
              <ul className="space-y-1">
                {steps.map((step, i) => (
                  <li key={i} className={i === steps.length - 1 ? "text-ink" : undefined}>
                    {step}
                    {i === steps.length - 1 ? "…" : ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        <div ref={bottom} />
      </div>

      <div className="border-t border-line bg-sunken p-3 space-y-2">
        {files.length > 0 && (
          <ul className="flex flex-wrap gap-2">
            {files.map((file) => (
              <li
                key={file.name}
                className="flex items-center gap-1 rounded-full border border-line bg-surface py-1 pr-1 pl-3 text-caption text-ink"
              >
                <Thumb file={file} />
                <span className="max-w-48 truncate">{file.name}</span>
                <button
                  type="button"
                  aria-label={`Убрать файл ${file.name}`}
                  className="cursor-pointer rounded-full p-1 text-ink-3 hover:bg-sunken hover:text-ink"
                  onClick={() => setFiles((prev) => prev.filter((f) => f !== file))}
                >
                  <X className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
        {turns.length === 1 && (
          <div className="flex flex-wrap gap-2">
            {QUICK_PROMPTS.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => sendText(q)}
                className="rounded-full border border-line bg-surface px-3 py-1 text-caption font-medium text-ink-2 hover:border-line-strong hover:text-ink cursor-pointer"
              >
                {q}
              </button>
            ))}
          </div>
        )}
        {kept.length > 0 && files.length === 0 && (
          <p className="text-caption text-ink-2">
            В разговоре остаётся: {kept.join(", ")}. Следующий вопрос можно задать без файла.
          </p>
        )}
        {voice.state === "listening" && (
          <p role="status" className="text-caption text-danger-ink">
            Слушаю: {clock(voice.seconds)} из {clock(voice.limit)}. Нажмите на квадрат, когда договорите.
          </p>
        )}
        {voice.state === "writing" && (
          <p role="status" className="text-caption text-ink-2">
            Записываю, что услышал…
          </p>
        )}
        {voice.error && (
          <p role="alert" className="text-caption text-danger-ink">
            {voice.error}
          </p>
        )}
        {noMic && (
          <p role="status" className="text-caption text-ink-2">
            По этому адресу браузер не даёт странице микрофон.{" "}
            {secure ? (
              <>
                Откройте портал по защищённому адресу:{" "}
                <a href={secure} className="text-brand underline">
                  {secure}
                </a>
                .{" "}
              </>
            ) : null}
            Или запишите голос на телефоне и приложите запись скрепкой.
          </p>
        )}
        <div className="flex flex-col gap-2">
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Вопрос или правка. Например: добавь розетку в детской на северной стене, 1000 мм от западного угла, высота 300"
            aria-label="Вопрос ИИ-ГИП"
            className="min-h-20 resize-none text-body-sm"
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendText(input);
              }
            }}
            onPaste={(e) => {
              const pasted = Array.from(e.clipboardData.files);
              if (!pasted.length) return;
              e.preventDefault();
              addFiles(pasted);
            }}
          />
          <div className="flex items-center gap-2">
            <input
              ref={picker}
              type="file"
              multiple
              accept={ACCEPTS}
              className="hidden"
              aria-label="Файл к вопросу"
              onChange={(e) => {
                addFiles(Array.from(e.target.files ?? []));
                e.target.value = "";
              }}
            />
            {phone && (
              <>
                <input
                  ref={camera}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  className="hidden"
                  aria-label="Снимок к вопросу"
                  onChange={(e) => {
                    addFiles(Array.from(e.target.files ?? []));
                    e.target.value = "";
                  }}
                />
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => camera.current?.click()}
                  title="Снять прибор, шильдик или место на объекте"
                  aria-label="Снять камерой"
                >
                  <Camera className="size-4" />
                </Button>
              </>
            )}
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => picker.current?.click()}
              title="Приложить файл: снимок, PDF, таблицу, документ или голосовую запись"
              aria-label="Приложить файл"
            >
              <Paperclip className="size-4" />
            </Button>
            <Button
              type="button"
              size="sm"
              variant={voice.state === "listening" ? "danger" : "secondary"}
              loading={voice.state === "writing"}
              onClick={() => {
                if (!voice.available) setNoMic(true);
                else if (voice.state === "listening") voice.stop();
                else void voice.start();
              }}
              title="Сказать вопрос голосом"
              aria-label={voice.state === "listening" ? "Закончить запись" : "Сказать голосом"}
            >
              {voice.state === "listening" ? <Square className="size-4" /> : <Mic className="size-4" />}
            </Button>
            <Button
              type="button"
              size="sm"
              className="ml-auto"
              loading={chatMut.isPending}
              onClick={() => sendText(input)}
              aria-label="Отправить сообщение ИИ"
            >
              <Send className="size-4" />
              Спросить
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
