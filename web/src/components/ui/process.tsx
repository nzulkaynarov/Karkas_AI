import { Calculator, Check, PenLine, Sparkles, UserCheck, UserPen, type LucideIcon } from "lucide-react";
import * as React from "react";

import { Badge, type Tone } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export const AI_NAME = "ИИ-ГИП";

// ---------- the rule of the product: code decides, the AI proposes, a person approves ----------

// Inside the firm a result is admitted («Допущено»); outside it is signed («Подписано»).
export type OriginKind = "code" | "ai" | "human" | "proxy" | "admit" | "signed";

const ORIGIN: Record<OriginKind, { tone: Tone; icon: LucideIcon; text: string }> = {
  code: { tone: "neutral", icon: Calculator, text: "Расчёт" },
  ai: { tone: "info", icon: Sparkles, text: `Предложение ${AI_NAME}` },
  human: { tone: "ok", icon: UserCheck, text: "Решение человека" },
  proxy: { tone: "neutral", icon: UserPen, text: "Внесено за участника" },
  admit: { tone: "info", icon: UserCheck, text: "Допущено" },
  signed: { tone: "ok", icon: PenLine, text: "Подписано" },
};

/** Where a value, a document or an answer comes from. Fixed vocabulary. */
export function OriginMark({
  kind,
  children,
  className,
}: {
  kind: OriginKind;
  children?: React.ReactNode;
  className?: string;
}) {
  const o = ORIGIN[kind];
  return (
    <Badge variant={o.tone} icon={o.icon} data-origin={kind} className={className}>
      {children ?? o.text}
    </Badge>
  );
}

export type RuleState = "ok" | "wait" | "off" | "bad";
const RULE_STATE: Record<RuleState, { bg: string; fg: string }> = {
  ok: { bg: "bg-ok-tint", fg: "text-ok-ink" },
  wait: { bg: "bg-attention-tint", fg: "text-attention-ink" },
  off: { bg: "bg-sunken", fg: "text-ink-2" },
  bad: { bg: "bg-danger-tint", fg: "text-danger-ink" },
};
type RuleCell = [RuleState, React.ReactNode];

/** One row: what the calculation says, what the AI proposed, what a person decided. */
export function RuleRow({ code, ai, human }: { code: RuleCell; ai: RuleCell; human: RuleCell }) {
  const cells: [RuleCell, LucideIcon, string][] = [
    [code, Calculator, "Расчёт"],
    [ai, Sparkles, AI_NAME],
    [human, UserCheck, "Человек"],
  ];
  return (
    <div
      role="group"
      aria-label={`Расчёт, предложение ${AI_NAME}, решение человека`}
      className="flex flex-wrap gap-1"
    >
      {cells.map(([[state, text], Icon, label]) => (
        <div
          key={label}
          data-state={state}
          className={cn("flex min-w-24 flex-1 flex-col gap-1 rounded-md px-3 py-2", RULE_STATE[state].bg)}
        >
          <span className={cn("inline-flex items-center gap-1 text-caption", RULE_STATE[state].fg)}>
            <Icon className="size-3.5" aria-hidden="true" />
            {label}
          </span>
          <span className="text-body-sm text-ink">{text}</span>
        </div>
      ))}
    </div>
  );
}

// ---------- stages of the object and steps of an assignment ----------

// Stage names come from the object template (the API), never from here.
// The eight steps of the reference process; internal work ends at «Проверка» (the first six).
export const STEPS = [
  "Задание",
  "Исходные",
  "Работа",
  "Результат",
  "Расчёт",
  "Проверка",
  "Пакет",
  "Подпись",
] as const;
export const STEPS_IN = STEPS.slice(0, 6);

/** The steps of this assignment: all eight, or six for internal work. */
export function stepsOf(task: { steps?: number }): readonly string[] {
  return task.steps === 6 ? STEPS_IN : STEPS;
}

/** Stage bar (or the steps of an assignment): done, current, ahead. Stages count from 0. */
export function StageBar({
  current,
  names,
  label = "Стадии объекта",
  start = 1,
}: {
  current: number;
  names: readonly string[];
  label?: string;
  /** The number of the first item: 0 for the object's stages, 1 for assignment steps. */
  start?: number;
}) {
  const frame = React.useRef<HTMLDivElement>(null);
  // Keep the current stage in sight when the bar is wider than the screen: start at the stage
  // before it, so no name is cut at the edge (centring left half a word on a phone, plan Ш4).
  React.useEffect(() => {
    const el = frame.current;
    const now = el?.querySelector<HTMLElement>('[aria-current="step"]');
    if (el && now && el.scrollWidth > el.clientWidth) {
      const from = (now.previousElementSibling as HTMLElement | null) ?? now;
      el.scrollLeft = from.getBoundingClientRect().left - el.getBoundingClientRect().left + el.scrollLeft - 4;
    }
  }, [current]);
  return (
    // On a phone the bar scrolls inside its own frame instead of breaking words.
    <div ref={frame} className="-mx-1 overflow-x-auto px-1 pb-1">
    <ol
      aria-label={label}
      className="grid gap-1"
      style={{
        gridTemplateColumns: `repeat(${names.length}, minmax(calc(var(--spacing) * 26), 1fr))`,
      }}
    >
      {names.map((name, i) => {
        const done = i < current;
        const now = i === current;
        return (
          <li
            key={name}
            aria-current={now ? "step" : undefined}
            className={cn(
              "flex min-w-0 flex-col gap-2 border-t-3 pt-2",
              done ? "border-ok" : now ? "border-brand" : "border-line",
            )}
          >
            <span
              className={cn(
                "inline-flex size-6 items-center justify-center rounded-full text-caption",
                done && "bg-ok text-on-brand",
                now && "bg-brand text-on-brand",
                !done && !now && "border border-line-strong bg-surface text-ink-2",
              )}
            >
              {done ? <Check className="size-3.5" aria-label="пройдено" /> : i + start}
            </span>
            <span
              className={cn(
                "text-label",
                now ? "text-brand" : done ? "text-ink" : "text-ink-2",
              )}
            >
              {name}
            </span>
          </li>
        );
      })}
    </ol>
    </div>
  );
}

// ---------- people ----------

// Initials from words that are names: «ООО «Металл-Цех»» gives «МЦ», not «О«».
const LEGAL_FORMS = new Set(["ООО", "ОАО", "ЗАО", "АО", "ИП", "ЧП", "LLC", "MCHJ"]);
const initials = (name: string) =>
  name
    .replace(/[^\p{L}\p{N}\s-]/gu, " ")
    .split(/[\s-]+/)
    .filter((w) => w && !LEGAL_FORMS.has(w.toUpperCase()))
    .map((w) => w[0].toUpperCase())
    .slice(0, 2)
    .join("");

export function Avatar({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  const box = { sm: "size-7", md: "size-9", lg: "size-11" }[size];
  if (name === AI_NAME)
    return (
      <span
        aria-hidden="true"
        className={cn("inline-flex shrink-0 items-center justify-center rounded-full bg-brand-deep text-on-brand", box)}
      >
        <Sparkles className="size-1/2" />
      </span>
    );
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-full bg-brand-tint text-caption font-semibold text-brand",
        box,
      )}
    >
      {initials(name)}
    </span>
  );
}

/** A participant: who, as what; a company is a participant too. */
export function Person({ name, role, right }: { name: string; role?: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <Avatar name={name} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-label text-ink">{name}</div>
        {role && <div className="truncate text-body-sm text-ink-2">{role}</div>}
      </div>
      {right}
    </div>
  );
}
