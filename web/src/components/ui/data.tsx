import {
  ArrowDown,
  ArrowRight,
  Check,
  Clock,
  FileText,
  Info,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import { Progress as ProgressPrimitive, Tabs as TabsPrimitive } from "radix-ui";
import * as React from "react";

import type { Tone } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

// ---------- table (scrolls inside its own frame on a phone) ----------

export function Table({ className, ...props }: React.ComponentProps<"table">) {
  return (
    <div className="w-full overflow-x-auto rounded-lg border border-line bg-surface">
      <table data-slot="table" className={cn("w-full border-collapse text-body-sm", className)} {...props} />
    </div>
  );
}
export const THead = (p: React.ComponentProps<"thead">) => <thead className="bg-sunken" {...p} />;
export const TBody = (p: React.ComponentProps<"tbody">) => <tbody {...p} />;
export function TR({ className, ...props }: React.ComponentProps<"tr">) {
  return <tr className={cn("border-b border-line last:border-b-0", className)} {...props} />;
}
export function TH({ className, ...props }: React.ComponentProps<"th">) {
  return (
    <th
      className={cn("px-4 py-3 text-left align-middle text-caption whitespace-nowrap text-ink-2", className)}
      {...props}
    />
  );
}
export function TD({ className, ...props }: React.ComponentProps<"td">) {
  return <td className={cn("px-4 py-3 align-middle text-ink", className)} {...props} />;
}

// ---------- tabs ----------

export const Tabs = TabsPrimitive.Root;
export function TabsList({ className, ...props }: React.ComponentProps<typeof TabsPrimitive.List>) {
  return (
    <TabsPrimitive.List
      className={cn("flex gap-1 overflow-x-auto border-b border-line", className)}
      {...props}
    />
  );
}
export function TabsTrigger({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Trigger>) {
  return (
    <TabsPrimitive.Trigger
      className={cn(
        "-mb-px inline-flex h-control cursor-pointer items-center gap-2 border-b-2 border-transparent px-3 text-label whitespace-nowrap text-ink-2",
        "hover:text-ink focus-visible:outline-2 focus-visible:outline-brand",
        "data-[state=active]:border-brand data-[state=active]:text-brand",
        className,
      )}
      {...props}
    />
  );
}
export const TabsContent = TabsPrimitive.Content;

// ---------- notice («плашка-сообщение») ----------

const NOTICE: Record<Tone, { cls: string; icon: LucideIcon; title: string }> = {
  neutral: { cls: "bg-sunken", icon: Info, title: "text-ink-2" },
  info: { cls: "bg-brand-tint", icon: Info, title: "text-brand" },
  attention: { cls: "bg-attention-tint", icon: Clock, title: "text-attention-ink" },
  ok: { cls: "bg-ok-tint", icon: Check, title: "text-ok-ink" },
  danger: { cls: "bg-danger-tint", icon: TriangleAlert, title: "text-danger-ink" },
};

export function Notice({
  tone = "info",
  title,
  children,
  action,
  className,
}: {
  tone?: Tone;
  title: React.ReactNode;
  children?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  const n = NOTICE[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn("flex flex-wrap items-start gap-3 rounded-md px-4 py-3", n.cls, className)}
    >
      <n.icon className={cn("mt-0.5 size-5 shrink-0", n.title)} aria-hidden="true" />
      <div className="min-w-60 flex-1">
        <div className={cn("text-label", n.title)}>{title}</div>
        {children && <div className="mt-0.5 text-body-sm text-ink">{children}</div>}
      </div>
      {action}
    </div>
  );
}

// ---------- progress ----------

export function Progress({ value, label }: { value: number; label?: React.ReactNode }) {
  const pct = Math.max(0, Math.min(100, Math.round(value)));
  return (
    <div className="flex flex-col gap-2">
      {label && (
        <div className="flex items-center gap-2">
          <span className="text-label text-ink">{label}</span>
          <span className="flex-1" />
          <span className="font-mono text-data text-ink">{pct}%</span>
        </div>
      )}
      <ProgressPrimitive.Root
        value={pct}
        aria-label={typeof label === "string" ? label : "Выполнено"}
        className="h-2 overflow-hidden rounded-full bg-sunken"
      >
        <ProgressPrimitive.Indicator
          className="h-full bg-brand transition-[width]"
          style={{ width: `${pct}%` }}
        />
      </ProgressPrimitive.Root>
    </div>
  );
}

// ---------- «Было → Станет» ----------

export function BeforeAfter({
  what,
  before,
  after,
  stacked = false,
}: {
  what: React.ReactNode;
  before: React.ReactNode;
  after: React.ReactNode;
  stacked?: boolean;
}) {
  const cell = "rounded-md px-4 py-3";
  const grow = stacked ? "flex-none" : "min-w-40 flex-1";
  const Arrow = stacked ? ArrowDown : ArrowRight;
  return (
    <div className={cn("flex items-stretch gap-3", stacked ? "flex-col gap-1" : "flex-wrap")}>
      <div className={cn(cell, grow, "bg-sunken")}>
        <div className="text-caption text-ink-2">Было · {what}</div>
        <div className="font-mono text-data-lg text-ink-2 line-through">{before}</div>
      </div>
      <div className="flex items-center justify-center text-ink-2">
        <Arrow className="size-5" aria-label="станет" />
      </div>
      <div className={cn(cell, grow, "bg-brand-tint")}>
        <div className="text-caption text-brand">Станет · {what}</div>
        <div className="font-mono text-data-lg text-ink">{after}</div>
      </div>
    </div>
  );
}

// ---------- file row, photo slot ----------

export function FileRow({
  name,
  meta,
  right,
  href,
}: {
  name: React.ReactNode;
  meta?: React.ReactNode;
  right?: React.ReactNode;
  href?: string;
}) {
  const title = href ? (
    <a href={href} className="text-label text-brand hover:underline">
      {name}
    </a>
  ) : (
    <span className="text-label text-ink">{name}</span>
  );
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-line py-3 last:border-b-0">
      <FileText className="size-5 shrink-0 text-ink-2" aria-hidden="true" />
      <div className="min-w-36 flex-1">
        <div>{title}</div>
        {meta && <div className="text-body-sm text-ink-2">{meta}</div>}
      </div>
      {right}
    </div>
  );
}

export function PhotoSlot({
  label,
  ratio = "4 / 3",
  className,
  children,
}: {
  label?: React.ReactNode;
  ratio?: string;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "flex w-full items-center justify-center overflow-hidden rounded-md bg-sunken text-caption text-ink-2",
        className,
      )}
      style={{ aspectRatio: ratio }}
    >
      {children ?? label}
    </div>
  );
}
