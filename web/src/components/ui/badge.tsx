import { Check, Clock, TriangleAlert, type LucideIcon } from "lucide-react";
import * as React from "react";

import { cn } from "@/lib/utils";

export type Tone = "neutral" | "info" | "attention" | "ok" | "danger";

const TONE: Record<Tone, { cls: string; icon: LucideIcon | null }> = {
  neutral: { cls: "bg-sunken text-ink-2", icon: null },
  info: { cls: "bg-brand-tint text-brand", icon: null },
  attention: { cls: "bg-attention-tint text-attention-ink", icon: Clock },
  ok: { cls: "bg-ok-tint text-ok-ink", icon: Check },
  danger: { cls: "bg-danger-tint text-danger-ink", icon: TriangleAlert },
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  /** Status tone; the three signal tones always carry their icon besides the word. */
  variant?: Tone;
  /** Another icon, or false for none. */
  icon?: LucideIcon | false;
}

/** Status badge: a word on a tinted ground; colour is never the only carrier of meaning. */
export function Badge({ variant = "neutral", icon, className, children, ...props }: BadgeProps) {
  const tone = TONE[variant];
  const Icon = icon === false ? null : (icon ?? tone.icon);
  return (
    <span
      data-slot="badge"
      data-tone={variant}
      className={cn(
        "inline-flex w-fit items-center gap-1 rounded-sm px-2 py-0.5 text-caption whitespace-nowrap",
        tone.cls,
        className,
      )}
      {...props}
    >
      {Icon && <Icon className="size-3" aria-hidden="true" />}
      {children}
    </span>
  );
}

/** «Ждёт вас»: the one solid signal of the product — the move is yours. */
export function YourTurn({
  children = "Ждёт вас",
  className,
}: {
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      data-slot="your-turn"
      className={cn(
        "inline-flex w-fit items-center gap-1 rounded-full bg-attention px-3 py-0.5 text-caption font-semibold whitespace-nowrap text-ink",
        className,
      )}
    >
      {children}
    </span>
  );
}
