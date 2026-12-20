import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Mic,
  Send,
  Sparkles,
} from "lucide-react";
import { useCallback, useState } from "react";

import { BaseGeometryConfirmDialog } from "@/components/BaseGeometryConfirmDialog";
import { Badge, Button, Card, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useDictation } from "@/lib/useDictation";
import type { AiChatMessage, AiProposal, JobRecord } from "@/types/api";

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  proposals?: AiProposal[];
  meta?: string;
}

const QUICK_PROMPTS = [
  "Окно О8 кухни 1360×1420 низ 860",
  "Линия 2.03 мощность 3800 Вт",
  "БКН котельной: измени объём на 200 л",
  "Кухня пом. 8: длина гарнитура 3800 мм",
  "Создай RFC: проверить высоту фартука кухни у окна О8",
  "Пересобери чертежи Старого дома EH",
];

interface AiCopilotPanelProps {
  onJobQueued?: (job: JobRecord) => void;
  onDataChanged?: () => void;
}

export function AiCopilotPanel({ onJobQueued, onDataChanged }: AiCopilotPanelProps) {
  const [input, setInput] = useState("");
  const [turns, setTurns] = useState<ChatTurn[]>([
    {
      role: "assistant",
      content:
        "Я — ИИ-ГИП Karkas Desk. Напишите правку проёма, мощности линии, запрос RFC или команду пересборки: я подготовлю проверяемую карточку «Было → Станет» перед записью в модель.",
    },
  ]);

  const statusQ = useQuery({ queryKey: ["ai-status"], queryFn: api.getAiStatus });

  const chatMut = useMutation({
    mutationFn: (msg: string) => {
      const history: AiChatMessage[] = turns.slice(-6).map((t) => ({
        role: t.role,
        content: t.content,
      }));
      return api.aiChat(msg, history);
    },
    onSuccess: (res) => {
      setTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply,
          proposals: res.proposals,
          meta: `${res.provider} · ${res.model}${res.llm_used ? " · LLM" : " · Diff Engine"}`,
        },
      ]);
    },
    onError: (err) => {
      setTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Ошибка обращения к ИИ-слою: ${err instanceof Error ? err.message : String(err)}`,
        },
      ]);
    },
  });

  // Opening edits rebuild 01_BASE_GEOMETRY: they go through the Base Geometry Lock dialog.
  const [pendingOpeningId, setPendingOpeningId] = useState<string | null>(null);

  const applyMut = useMutation({
    mutationFn: ({ id, confirm }: { id: string; confirm: boolean }) =>
      api.applyAiProposal(id, confirm),
    onSettled: () => setPendingOpeningId(null),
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
        { role: "assistant", content: `Применено: ${res.message}` },
      ]);
      if (res.job) {
        onJobQueued?.(res.job);
      }
      onDataChanged?.();
    },
  });

  function sendText(text: string) {
    const clean = text.trim();
    if (!clean || chatMut.isPending) return;
    setTurns((prev) => [...prev, { role: "user", content: clean }]);
    setInput("");
    chatMut.mutate(clean);
  }

  const appendPhrase = useCallback(
    (phrase: string) => setInput((prev) => (prev ? `${prev} ${phrase}` : phrase)),
    [],
  );
  const {
    supported: speechSupported,
    listening,
    start: startVoiceDictation,
  } = useDictation(appendPhrase);

  return (
    <Card className="flex h-full min-h-135 flex-col overflow-hidden border-line bg-surface">
      <div className="flex items-center justify-between border-b border-line bg-brand px-4 py-3 text-on-brand">
        <div className="flex items-center gap-2">
          <Bot className="size-5 text-ok-tint" />
          <div>
            <h2 className="text-body-sm font-bold">ИИ-ГИП (Live-правки)</h2>
            <p className="text-caption text-on-deep-2">
              {statusQ.data
                ? `${statusQ.data.provider} · ${statusQ.data.model}`
                : "LiteLLM / Ollama"}
            </p>
          </div>
        </div>
        <Badge variant={statusQ.data?.langfuse_enabled ? "ok" : "neutral"}>
          {statusQ.data?.langfuse_enabled ? "Langfuse ON" : "Diff Gate"}
        </Badge>
      </div>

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
              <p className="leading-relaxed">{turn.content}</p>
              {turn.meta && (
                <p className="mt-1 text-caption font-medium text-ink-3">{turn.meta}</p>
              )}
            </div>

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
                      {dom.split("_")[0]}
                    </Badge>
                  ))}
                </div>
                {prop.applied ? (
                  <div className="inline-flex items-center gap-2 font-semibold text-ok-ink">
                    <CheckCircle2 className="size-4" />
                    Применено
                  </div>
                ) : (
                  <Button
                    size="sm"
                    variant="primary"
                    className="w-full"
                    loading={applyMut.isPending}
                    onClick={() =>
                      prop.action_type === "update_opening"
                        ? setPendingOpeningId(prop.proposal_id)
                        : applyMut.mutate({ id: prop.proposal_id, confirm: false })
                    }
                  >
                    <Sparkles className="size-3.5" />
                    Применить и обновить
                  </Button>
                )}
              </div>
            ))}
          </div>
        ))}
      </div>

      <div className="border-t border-line bg-sunken p-3 space-y-2">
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
        <div className="flex items-end gap-2">
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Например: Окно О8 кухни 1360×1420 низ 860..."
            className="min-h-14 resize-none text-caption"
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendText(input);
              }
            }}
          />
          <div className="flex flex-col gap-2">
            {speechSupported && (
              <Button
                type="button"
                size="sm"
                variant={listening ? "danger" : "secondary"}
                onClick={startVoiceDictation}
                title="Голосовой ввод"
              >
                <Mic className="size-4" />
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              loading={chatMut.isPending}
              onClick={() => sendText(input)}
              aria-label="Отправить сообщение ИИ"
            >
              <Send className="size-4" />
            </Button>
          </div>
        </div>
      </div>
      <BaseGeometryConfirmDialog
        open={pendingOpeningId !== null}
        actionLabel="Применить правку проёма из ИИ-ГИПа в eh_table.csv и пересобрать проект"
        loading={applyMut.isPending}
        onCancel={() => setPendingOpeningId(null)}
        onConfirm={() => pendingOpeningId && applyMut.mutate({ id: pendingOpeningId, confirm: true })}
      />
    </Card>
  );
}
