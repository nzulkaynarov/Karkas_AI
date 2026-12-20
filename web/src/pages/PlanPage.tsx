import { useQuery } from "@tanstack/react-query";
import { MapPinPlus, Minus, Plus, ScanLine } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { ElementCard } from "@/components/ElementCard";
import { ISSUE_STATUS_LABEL, NewIssueSheet, isActiveIssue } from "@/components/issues";
import { PlanView, VERIFIED_STATUSES, elementLocation } from "@/components/PlanView";
import { Button, Card, cn } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { roomLabel, roomNames } from "@/lib/rooms";
import type { EhSectionResponse, IssueLocation, IssueSummary } from "@/types/api";

const ZOOM_STEPS = [1, 1.5, 2, 3];

/** Site plan for the phone: tap a room or an opening, raise an issue on the spot. */
export function PlanPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const canWrite = hasRole(user, "foreman");
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const [zoom, setZoom] = useState(0);
  const highlightIssueId = Number(searchParams.get("issue")) || null;
  const [room, setRoom] = useState<number | null>(() => Number(searchParams.get("room")) || null);
  const [element, setElement] = useState<string | null>(null);
  const [placing, setPlacing] = useState(false);
  const [draft, setDraft] = useState<Partial<IssueLocation> | null>(null);

  const section = sectionQ.data;
  const issues = issuesQ.data ?? [];
  const record = section?.opening_records.find((r) => r.mark === element) ?? null;

  // Opened from an issue ("Показать на плане"): select its room once the issue is known.
  const highlighted = issues.find((i) => i.id === highlightIssueId);
  const [roomFromIssue, setRoomFromIssue] = useState<number | null>(null);
  if (highlighted && highlighted.id !== roomFromIssue) {
    setRoomFromIssue(highlighted.id);
    if (highlighted.location.room_num != null) setRoom(highlighted.location.room_num);
  }

  if (sectionQ.isError) {
    return (
      <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">
        Не удалось загрузить план: {sectionQ.error.message}
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-stone-900">План дома</h1>
          <p className="text-sm text-stone-600">
            Коснитесь помещения или проёма. Пунктир — ещё не обмерено.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {section && section.wall_polys.length > 0 && (
            <div className="flex gap-1">
              <Button
                size="sm"
                variant="outline"
                className="size-11 p-0"
                aria-label="Увеличить план"
                disabled={zoom === ZOOM_STEPS.length - 1}
                onClick={() => setZoom((z) => Math.min(z + 1, ZOOM_STEPS.length - 1))}
              >
                <Plus className="size-5" />
              </Button>
              <Button
                size="sm"
                variant="outline"
                className="size-11 p-0"
                aria-label="Уменьшить план"
                disabled={zoom === 0}
                onClick={() => setZoom((z) => Math.max(z - 1, 0))}
              >
                <Minus className="size-5" />
              </Button>
            </div>
          )}
          {canWrite && (
            <Button
              variant={placing ? "default" : "outline"}
              className="min-h-[44px]"
              aria-pressed={placing}
              onClick={() => setPlacing((v) => !v)}
            >
              <MapPinPlus className="size-4" />
              {placing ? "Коснитесь места… (отмена)" : "Замечание на плане"}
            </Button>
          )}
        </div>
      </div>

      {!section ? (
        <p className="text-sm text-stone-500">Загрузка плана…</p>
      ) : section.wall_polys.length === 0 ? (
        <Card className="p-5 text-sm text-stone-600">План ещё не собран.</Card>
      ) : (
        <div>
          <div className="overflow-auto rounded-xl border border-stone-200 bg-white" style={{ touchAction: "pan-x pan-y" }}>
            <div style={{ width: `${ZOOM_STEPS[zoom] * 100}%` }}>
              <PlanView
                section={section}
                issues={issues}
                selectedRoom={room}
                selectedElement={element}
                highlightIssueId={highlightIssueId}
                placing={placing}
                className="block aspect-[15200/12400] h-auto w-full"
                onRoomClick={(num) => setRoom((cur) => (cur === num ? null : num))}
                onOpeningClick={setElement}
                onPinClick={(issue) => navigate(`/issues/${issue.id}`)}
                onPlace={(loc) => {
                  setPlacing(false);
                  setDraft(loc);
                }}
              />
            </div>
          </div>
        </div>
      )}

      {section && room !== null && (
        <RoomPanel
          section={section}
          room={room}
          canWrite={canWrite}
          issues={issues.filter((i) => i.location.room_num === room && isActiveIssue(i))}
          onOpening={setElement}
          onNewIssue={() => {
            const rm = section.rooms.find((r) => r.num === room);
            setDraft({
              room_num: room,
              plan_x_mm: rm ? Math.round(rm.center[0]) : null,
              plan_y_mm: rm ? Math.round(rm.center[1]) : null,
            });
          }}
        />
      )}

      <ElementCard
        record={record}
        issues={issues}
        onClose={() => setElement(null)}
        onNewIssue={(rec) => section && setDraft(elementLocation(section, rec.mark))}
      />
      <NewIssueSheet
        open={draft !== null}
        onClose={() => setDraft(null)}
        location={draft ?? undefined}
        onCreated={(issue) => navigate(`/issues/${issue.id}`)}
      />
    </div>
  );
}

function RoomPanel({
  section,
  room,
  canWrite,
  issues,
  onOpening,
  onNewIssue,
}: {
  section: EhSectionResponse;
  room: number;
  canWrite: boolean;
  issues: IssueSummary[];
  onOpening: (mark: string) => void;
  onNewIssue: () => void;
}) {
  const rm = section.rooms.find((r) => r.num === room);
  const openings = section.opening_records.filter((r) => r.room_nums.includes(room));
  const [showOpenings, setShowOpenings] = useState(false);
  if (!rm) return null;
  const [x0, y0, x1, y1] = rm.bounds;

  return (
    <Card className="space-y-4 p-4" aria-label={roomLabel(room, roomNames(section))}>
      <div>
        <h2 className="text-lg font-bold text-stone-900">{roomLabel(room, roomNames(section))}</h2>
        <p className="text-sm text-stone-600">
          {Math.round(x1 - x0)} × {Math.round(y1 - y0)} мм по плану · {rm.area_m2} м²
        </p>
      </div>

      {issues.length > 0 && (
        <ul className="divide-y divide-stone-200 rounded-lg border border-stone-200">
          {issues.map((issue) => (
            <li key={issue.id}>
              <Link
                to={`/issues/${issue.id}`}
                className="flex min-h-[48px] flex-col justify-center px-3 py-2 hover:bg-stone-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-slate-900"
              >
                <span className="font-medium text-stone-900">
                  {issue.number} {issue.title}
                </span>
                <span className="text-sm text-stone-600">
                  {ISSUE_STATUS_LABEL[issue.status]} · ход:{" "}
                  {issue.ball_is_mine ? "вы" : (issue.ball?.label ?? "—")}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {canWrite && (
          <Button className="min-h-[48px]" onClick={onNewIssue}>
            Замечание здесь
          </Button>
        )}
        {canWrite && (
          <Link
            to="/model?step=2"
            className="inline-flex min-h-[48px] items-center justify-center gap-2 rounded-lg border border-stone-300 bg-white px-4 text-sm font-semibold hover:bg-stone-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
          >
            <ScanLine className="size-4" /> Обмерить сканером
          </Link>
        )}
        <Button
          variant="outline"
          className="min-h-[48px]"
          aria-expanded={showOpenings}
          onClick={() => setShowOpenings((v) => !v)}
        >
          Проёмы и размеры ({openings.length})
        </Button>
      </div>

      {showOpenings && (
        <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {openings.map((op) => (
            <li key={op.record_id}>
              <button
                type="button"
                onClick={() => onOpening(op.mark)}
                className="flex min-h-[48px] w-full items-center justify-between gap-2 rounded-lg border border-stone-200 px-3 py-2 text-left hover:bg-stone-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
              >
                <span className="font-bold text-stone-900">{op.mark}</span>
                <span className="text-sm text-stone-700">
                  {Math.round(op.width_mm)} × {Math.round(op.height_mm)}, низ {Math.round(op.sill_mm)}
                </span>
                <span
                  className={cn(
                    "text-xs font-semibold",
                    VERIFIED_STATUSES.has(op.status) ? "text-emerald-800" : "text-amber-800",
                  )}
                >
                  {VERIFIED_STATUSES.has(op.status) ? "проверено" : "без замера"}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
