// Issues pinned in the 3D scene: a shared store (the panel and the pins read it) and the pins
// themselves, drawn inside the editor's canvas through `viewerSceneSlot`.
import { Html } from "@react-three/drei";
import { useSyncExternalStore } from "react";

import type { IssueStatus, IssueSummary, Vec3 } from "@/types/api";

export interface PinState {
  issues: IssueSummary[];
  selectedId: number | null;
  /** Waiting for a click in the scene to place a new pin. */
  picking: boolean;
  /** The signed-in role may raise issues (everyone but the guest). */
  canCreate: boolean;
}

let state: PinState = { issues: [], selectedId: null, picking: false, canCreate: false };
const listeners = new Set<() => void>();

export const pinStore = {
  get: (): PinState => state,
  update(patch: Partial<PinState>): void {
    state = { ...state, ...patch };
    for (const l of listeners) l();
  },
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  },
};

export function usePins(): PinState {
  return useSyncExternalStore(pinStore.subscribe, pinStore.get);
}

export const STATUS_LABEL: Record<IssueStatus, string> = {
  open: "открыто",
  proposed: "есть решение",
  resolved: "решено",
  rejected: "отклонено",
};

/** Pin colours by status: red — needs work, blue — a proposal waits, green/grey — closed. */
export const STATUS_COLOR: Record<IssueStatus, string> = {
  open: "#dc2626",
  proposed: "#2563eb",
  resolved: "#16a34a",
  rejected: "#6b7280",
};

export function pinnedIssues(issues: IssueSummary[]): (IssueSummary & { point: Vec3 })[] {
  return issues.flatMap((issue) => {
    const point = issue.location.scene?.point;
    return point ? [{ ...issue, point }] : [];
  });
}

export function IssuePins() {
  const { issues, selectedId } = usePins();
  return (
    <>
      {pinnedIssues(issues).map((issue) => (
        <Html key={issue.id} position={issue.point} center zIndexRange={[20, 0]}>
          <button
            type="button"
            onClick={() => pinStore.update({ selectedId: issue.id })}
            title={`${issue.number}: ${issue.title} — ${STATUS_LABEL[issue.status]}`}
            aria-label={`Замечание ${issue.number}: ${issue.title}`}
            style={{
              background: STATUS_COLOR[issue.status],
              outline: issue.id === selectedId ? "3px solid #fde047" : "2px solid white",
            }}
            className="flex h-7 min-w-7 items-center justify-center rounded-full px-1.5 font-semibold text-[11px] text-white shadow-md"
          >
            {issue.number.replace(/^\D+/, "")}
          </button>
        </Html>
      ))}
    </>
  );
}
