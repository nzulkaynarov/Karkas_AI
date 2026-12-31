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

/**
 * The house plan on «Модель» → «План», the same on a phone and a computer: tap a room or an
 * opening, raise an issue on the spot. `?issue=` selects that issue's room, `?element=` opens
 * an opening's card.
 */
export function ModelPlan() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const canWrite = hasRole(user, "foreman");
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const [zoom, setZoom] = useState(0);
  const highlightIssueId = Number(searchParams.get("issue")) || null;
  const [room, setRoom] = useState<number | null>(() => Number(searchParams.get("room")) || null);
  const [element, setElement] = useState<string | null>(() => searchParams.get("element"));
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
      <p role="alert" className="rounded-md bg-danger-tint p-3 text-body-sm text-danger-ink">
        Не удалось загрузить план: {sectionQ.error.message}
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 flex-1 basis-80 text-body-sm text-ink-2">
          {section && section.opening_records.length === 0 && section.openings.length > 0
            ? "Коснитесь помещения. Проёмы — как в файле дома, на месте не обмерены."
            : "Коснитесь помещения или проёма. Пунктир — ещё не обмерено."}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          {section && section.wall_polys.length > 0 && (
            <div className="flex gap-1">
              <Button
                size="sm"
                variant="secondary"
                className="size-11 p-0"
                aria-label="Увеличить план"
                disabled={zoom === ZOOM_STEPS.length - 1}
                onClick={() => setZoom((z) => Math.min(z + 1, ZOOM_STEPS.length - 1))}
              >
                <Plus className="size-5" />
              </Button>
              <Button
                size="sm"
                variant="secondary"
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
              variant={placing ? "primary" : "secondary"}
              className="min-h-control"
              aria-pressed={placing}
              onClick={() => setPlacing((v) => !v)}
            >
              <MapPinPlus className="size-4" />
              {placing ? "Коснитесь места… (отмена)" : "Замечание на плане"}
            </Button>
          )}
        </div>
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
      {!section ? (
        <p className="text-body-sm text-ink-3">Загрузка плана…</p>
      ) : section.wall_polys.length === 0 ? (
        <Card className="p-6 text-body-sm text-ink-2">План ещё не собран.</Card>
      ) : (
        <div>
          <div className="overflow-auto rounded-lg border border-line bg-sunken" style={{ touchAction: "pan-x pan-y" }}>
            <div style={{ width: `${ZOOM_STEPS[zoom] * 100}%` }}>
              <PlanView
                section={section}
                issues={issues}
                selectedRoom={room}
                selectedElement={element}
                highlightIssueId={highlightIssueId}
                placing={placing}
                className={cn(
                  "block aspect-[15200/12400] h-auto w-full",
                  // The whole plan stays on a large screen; zoomed in, it scrolls.
                  zoom === 0 && "wide:max-h-[max(calc(100dvh-var(--spacing)*95),calc(var(--spacing)*150))]",
                )}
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
      </div>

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
        <h2 className="text-h2 font-bold text-ink">{roomLabel(room, roomNames(section))}</h2>
        <p className="text-body-sm text-ink-2">
          {Math.round(x1 - x0)} × {Math.round(y1 - y0)} мм по плану · {rm.area_m2} м²
        </p>
      </div>

      {issues.length > 0 && (
        <ul className="divide-y divide-line rounded-md border border-line">
          {issues.map((issue) => (
            <li key={issue.id}>
              <Link
                to={`/issues/${issue.id}`}
                className="flex min-h-12 flex-col justify-center px-3 py-2 hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand"
              >
                <span className="font-medium text-ink">
                  {issue.number} {issue.title}
                </span>
                <span className="text-body-sm text-ink-2">
                  {ISSUE_STATUS_LABEL[issue.status]} · ход:{" "}
                  {issue.ball_is_mine ? "вы" : (issue.ball?.label ?? "—")}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}

      {/* The card is as wide as its place (beside the plan or a sheet), not as the screen. */}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(calc(var(--spacing)*48),100%),1fr))] gap-2">
        {canWrite && (
          <Button className="min-h-12" onClick={onNewIssue}>
            Замечание здесь
          </Button>
        )}
        {canWrite && (
          <Link
            to="/source?tab=measurements"
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-body-sm font-semibold hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          >
            <ScanLine className="size-4" /> Обмерить сканером
          </Link>
        )}
        <Button
          variant="secondary"
          className="min-h-12"
          aria-expanded={showOpenings}
          onClick={() => setShowOpenings((v) => !v)}
        >
          Проёмы и размеры ({openings.length})
        </Button>
      </div>

      {showOpenings && (
        <ul className="grid grid-cols-[repeat(auto-fit,minmax(min(calc(var(--spacing)*48),100%),1fr))] gap-2">
          {openings.map((op) => (
            <li key={op.record_id}>
              <button
                type="button"
                onClick={() => onOpening(op.mark)}
                className="flex min-h-12 w-full items-center justify-between gap-2 rounded-md border border-line px-3 py-2 text-left hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
              >
                <span className="font-bold text-ink">{op.mark}</span>
                <span className="text-body-sm text-ink-2">
                  {Math.round(op.width_mm)} × {Math.round(op.height_mm)}, низ {Math.round(op.sill_mm)}
                </span>
                <span
                  className={cn(
                    "text-caption font-semibold",
                    VERIFIED_STATUSES.has(op.status) ? "text-ok-ink" : "text-attention-ink",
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
