import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

import tokens from "../../../docs/design/tokens.json";

// The design code's type styles are font sizes (text-h1), not colours (text-ink): tell the
// merger, or `cn("text-ink", "text-h1")` would keep only one of them.
const TYPE_STYLES = tokens.type.groups.flatMap((g) => g.styles.map((s) => s.name));
const twMerge = extendTailwindMerge({
  extend: { classGroups: { "font-size": [{ text: TYPE_STYLES }] } },
});

/** Joins class names; later Tailwind classes win over earlier ones (shadcn/ui convention). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} МБ`;
}

/** Money as the design code writes it: whole dollars, Russian digit groups, «42 457 $». */
export function formatUsd(usd: number): string {
  return `${Math.round(usd).toLocaleString("ru-RU")} $`;
}
