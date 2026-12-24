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

/**
 * A date in words (design code «Язык»): «сегодня, 09:40», «20 декабря»; the year only when
 * it is not the current one. `withTime` adds the time to other days too.
 */
export function formatDay(iso: string, withTime = false): string {
  const date = new Date(iso.length === 10 ? `${iso}T12:00:00` : iso);
  const now = new Date();
  const time = date.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  if (iso.length > 10 && date.toDateString() === now.toDateString()) return `сегодня, ${time}`;
  const day = date.toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "long",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
  return withTime && iso.length > 10 ? `${day}, ${time}` : day;
}

/** Put a text into the clipboard; false when the browser refuses (then show the text itself). */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // A page opened by plain http has no clipboard API: the older way still works there.
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    area.remove();
  }
}
