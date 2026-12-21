import { PenLine } from "lucide-react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui";
import type { StageGate } from "@/types/api";

const GATE_BADGE: Record<StageGate["state"], { tone: "ok" | "attention"; text: string }> = {
  ok: { tone: "ok", text: "Выполнено" },
  wait: { tone: "attention", text: "Не выполнено" },
  sign: { tone: "attention", text: "Нужна подпись инженера" },
};

/** The conditions of a gate, checked by code; each failing one links to what fails it. */
export function GateList({ gates, here }: { gates: StageGate[]; here?: string }) {
  if (gates.length === 0) return <p className="text-body-sm text-ink-2">У стадии нет условий перехода.</p>;
  return (
    <ul className="-my-3" aria-label="Условия перехода">
      {gates.map((g) => (
        <li
          key={g.key}
          data-state={g.state}
          className="flex flex-wrap items-start gap-3 border-b border-line py-3 last:border-b-0"
        >
          <div className="min-w-0 flex-1 basis-80">
            <div className="text-label text-ink">{g.title}</div>
            {g.detail && <div className="text-body-sm text-ink-2">{g.detail}</div>}
            {g.links.some((l) => l.to !== here) && (
              <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
                {g.links.filter((l) => l.to !== here).map((l) => (
                  <Link key={l.to + l.label} to={l.to} className="text-body-sm text-brand hover:underline">
                    {l.label}
                  </Link>
                ))}
              </div>
            )}
          </div>
          <Badge variant={GATE_BADGE[g.state].tone} icon={g.state === "sign" ? PenLine : undefined}>
            {/* The stage result is signed from outside, not by an engineer. */}
            {g.key === "outcome_signed" && g.state === "sign" ? "Нужна подпись" : GATE_BADGE[g.state].text}
          </Badge>
        </li>
      ))}
    </ul>
  );
}
