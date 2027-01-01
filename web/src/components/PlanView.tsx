import { useMemo, useRef } from "react";

import { ISSUE_PIN_COLOR, ISSUE_STATUS_LABEL, isActiveIssue } from "@/components/issues";
import type { EhSectionResponse, IssueLocation, IssueSummary } from "@/types/api";

/** Openings (and rooms, for taps inside walls) closer than this are taken as the place. */
export const OPENING_SNAP_MM = 700;
/** Opening record statuses that carry verified dimensions; others are drawn dashed. */
export const VERIFIED_STATUSES = new Set(["замер", "решение"]);
const PILOT_VIEW_MM = [15200, 12400]; // the view the sizes of text and lines were chosen for

/** The plan with room around it: the house's own bounds, whatever house it is. */
function viewOf(bounds: number[]): { box: string; k: number } {
  const [x0, y0, x1, y1] = bounds;
  const pad = Math.max(x1 - x0, y1 - y0) * 0.085;
  const width = x1 - x0 + 2 * pad;
  const height = y1 - y0 + 2 * pad;
  return {
    box: `${Math.round(x0 - pad)} ${Math.round(-y1 - pad)} ${Math.round(width)} ${Math.round(height)}`,
    // the plan is fitted by its longer side: a tall narrow house is as large as its height lets
    k: width > 0 ? Math.max(width / PILOT_VIEW_MM[0], height / PILOT_VIEW_MM[1]) : 1,
  };
}

type Opening = EhSectionResponse["openings"][number];

export function openingMark(op: Opening): string {
  if (op.mark) return op.mark;
  const num = op.name.split("_").pop()?.replace(/^0/, "") ?? "";
  return op.kind === "IfcWindow" ? `О${num}` : `Д${num}`;
}

export function openingCenter(op: Opening): [number, number] {
  const [x0, y0, x1, y1] = op.bbox;
  return [(x0 + x1) / 2, (y0 + y1) / 2];
}

function polyToPath(poly: { ext: [number, number][]; holes: [number, number][][] }): string {
  const ring = (pts: [number, number][]) => {
    if (!pts.length) return "";
    return `M ${pts[0][0]} ${-pts[0][1]} ` + pts.slice(1).map((p) => `L ${p[0]} ${-p[1]}`).join(" ") + " Z";
  };
  return [ring(poly.ext), ...(poly.holes || []).map(ring)].filter(Boolean).join(" ");
}

/** Resolves a tapped plan point (model mm) to room + nearest opening. */
export function locateOnPlan(section: EhSectionResponse, x: number, y: number): Partial<IssueLocation> {
  // A tap inside a wall (e.g. on a window) belongs to the closest room within snap range.
  let room: { num: number; dist: number } | null = null;
  for (const rm of section.rooms) {
    const [x0, y0, x1, y1] = rm.bounds;
    const dist = Math.hypot(Math.max(x0 - x, 0, x - x1), Math.max(y0 - y, 0, y - y1));
    if (dist <= OPENING_SNAP_MM && (!room || dist < room.dist)) room = { num: rm.num, dist };
  }
  let nearest: { mark: string; dist: number } | null = null;
  for (const op of section.openings) {
    const [cx, cy] = openingCenter(op);
    const dist = Math.hypot(cx - x, cy - y);
    if (dist <= OPENING_SNAP_MM && (!nearest || dist < nearest.dist)) {
      nearest = { mark: openingMark(op), dist };
    }
  }
  return {
    room_num: room?.num ?? null,
    element_mark: nearest?.mark ?? null,
    plan_x_mm: Math.round(x),
    plan_y_mm: Math.round(y),
  };
}

/** Where to draw an issue pin: its own point, else its element, else its room centre. */
export function pinPosition(issue: IssueSummary, section: EhSectionResponse): [number, number] | null {
  const loc = issue.location;
  if (loc.plan_x_mm != null && loc.plan_y_mm != null) return [loc.plan_x_mm, loc.plan_y_mm];
  if (loc.element_mark) {
    const op = section.openings.find((o) => openingMark(o) === loc.element_mark);
    if (op) return openingCenter(op);
  }
  if (loc.room_num != null) {
    const room = section.rooms.find((rm) => rm.num === loc.room_num);
    if (room) return [room.center[0], room.center[1]];
  }
  return null;
}

/** Location of an opening for a new issue: its room and centre point. */
export function elementLocation(section: EhSectionResponse, mark: string): Partial<IssueLocation> {
  const op = section.openings.find((o) => openingMark(o) === mark);
  const rec = section.opening_records.find((r) => r.mark === mark);
  const [x, y] = op ? openingCenter(op) : [null, null];
  return { room_num: rec?.room_nums[0] ?? null, element_mark: mark, plan_x_mm: x, plan_y_mm: y };
}

export function activePins(
  section: EhSectionResponse | undefined,
  issues: IssueSummary[],
  highlightIssueId: number | null,
) {
  if (!section) return [];
  return issues
    .filter((issue) => isActiveIssue(issue) || issue.id === highlightIssueId)
    .flatMap((issue) => {
      const pos = pinPosition(issue, section);
      return pos ? [{ issue, x: pos[0], y: pos[1] }] : [];
    });
}

/**
 * The EH floor plan at +1200 mm in model millimetres: rooms, walls, openings (dashed when
 * their size is not verified yet) and issue pins coloured by status.
 */
export function PlanView({
  section,
  issues,
  selectedRoom = null,
  selectedElement = null,
  highlightIssueId = null,
  placing = false,
  className = "h-95 w-full",
  onRoomClick,
  onOpeningClick,
  onPinClick,
  onPlace,
}: {
  section: EhSectionResponse;
  issues: IssueSummary[];
  selectedRoom?: number | null;
  selectedElement?: string | null;
  highlightIssueId?: number | null;
  /** While true, a tap anywhere picks a place (rooms, openings and pins ignore it). */
  placing?: boolean;
  className?: string;
  onRoomClick?: (num: number) => void;
  onOpeningClick?: (mark: string) => void;
  onPinClick?: (issue: IssueSummary) => void;
  onPlace?: (location: Partial<IssueLocation>) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const view = useMemo(() => viewOf(section.bounds_mm), [section.bounds_mm]);
  const k = view.k; // a smaller house is drawn larger: text and lines keep their share of it
  const statusByElement = useMemo(() => {
    const map = new Map<string, string>();
    for (const rec of section.opening_records) {
      if (rec.element_name) map.set(rec.element_name, rec.status);
    }
    return map;
  }, [section]);
  // The highlighted pin is drawn last, so it stays on top of pins at the same spot.
  const pins = activePins(section, issues, highlightIssueId).sort(
    (a, b) => Number(a.issue.id === highlightIssueId) - Number(b.issue.id === highlightIssueId),
  );

  function handleClick(e: React.MouseEvent<SVGSVGElement>) {
    if (!placing || !onPlace || !svgRef.current) return;
    const ctm = svgRef.current.getScreenCTM();
    if (!ctm) return;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
    onPlace(locateOnPlan(section, pt.x, -pt.y));
  }

  return (
    <svg
      ref={svgRef}
      viewBox={view.box}
      className={`${className} rounded-md bg-sunken ${placing ? "cursor-crosshair ring-2 ring-brand" : ""}`}
      role="img"
      aria-label="План дома"
      onClick={handleClick}
    >
      {(section.captions ?? []).map((c) => (
        <text
          key={c.text}
          x={c.x}
          y={-c.y - 260 * k}
          textAnchor="middle"
          fontSize={230 * k}
          fontWeight="bold"
          fill="var(--color-ink-2)"
        >
          {c.text}
        </text>
      ))}
      {section.rooms.map((rm) => {
        const [x0, y0, x1, y1] = rm.bounds;
        const active = selectedRoom === rm.num;
        const small = rm.area_m2 < 5.2;
        const boiler = (rm.name ?? "").includes("Котельн"); // gas: a licensed engineer's to sign
        return (
          <g
            key={rm.num}
            className={onRoomClick && !placing ? "cursor-pointer" : undefined}
            onClick={() => {
              if (!placing) onRoomClick?.(rm.num);
            }}
          >
            <rect
              x={x0}
              y={-y1}
              width={x1 - x0}
              height={y1 - y0}
              fill={active ? "var(--color-brand-tint)" : boiler ? "var(--color-danger-tint)" : "var(--color-surface)"}
              stroke={active ? "var(--color-brand)" : "var(--color-line)"}
              strokeWidth={(active ? 55 : 18) * k}
            />
            <text
              x={rm.center[0]}
              y={-rm.center[1] - 120 * k}
              textAnchor="middle"
              fontSize={(small ? 200 : 250) * k}
              fontWeight="bold"
              fill="var(--color-ink)"
            >
              {`пом. ${rm.num}`}
            </text>
            <text
              x={rm.center[0]}
              y={-rm.center[1] + 150 * k}
              textAnchor="middle"
              fontSize={(small ? 150 : 180) * k}
              fill="var(--color-ink-2)"
            >
              {rm.name ? `${rm.name} · ${rm.area_m2} м²` : `${rm.area_m2} м²`}
            </text>
          </g>
        );
      })}
      {section.wall_polys.map((poly, idx) => (
        <path
          key={idx}
          d={polyToPath(poly)}
          fill="var(--color-line)"
          fillRule="evenodd"
          stroke="var(--color-ink-2)"
          strokeWidth={28 * k}
        />
      ))}
      {section.openings.map((op) => {
        const [x0, y0, x1, y1] = op.bbox;
        const [cx, cy] = openingCenter(op);
        const w = Math.max(x1 - x0, 260 * k);
        const h = Math.max(y1 - y0, 260 * k);
        const verified = VERIFIED_STATUSES.has(statusByElement.get(op.name) ?? "");
        const mark = openingMark(op);
        const fill = verified ? "var(--color-ok-tint)" : op.kind === "IfcWindow" ? "var(--color-attention-tint)" : "var(--color-attention-tint)";
        const stroke = verified ? "var(--color-ok)" : op.kind === "IfcWindow" ? "var(--color-attention-ink)" : "var(--color-attention-ink)";
        const clickable = Boolean(onOpeningClick) && !placing;
        return (
          <g
            key={op.name}
            className={clickable ? "cursor-pointer" : undefined}
            onClick={(e) => {
              if (!clickable) return;
              e.stopPropagation();
              onOpeningClick?.(mark);
            }}
          >
            <title>{verified ? `${mark}: открыть карточку` : `${mark}: ещё не обмерен`}</title>
            {selectedElement === mark && (
              <rect
                x={cx - w / 2 - 120 * k}
                y={-(cy + h / 2) - 120 * k}
                width={w + 240 * k}
                height={h + 240 * k}
                fill="none"
                stroke="var(--color-ink)"
                strokeWidth={45 * k}
              />
            )}
            <rect
              x={cx - w / 2}
              y={-(cy + h / 2)}
              width={w}
              height={h}
              fill={fill}
              stroke={stroke}
              strokeWidth={26 * k}
              strokeDasharray={verified ? undefined : `${90 * k} ${60 * k}`}
            />
            <text x={cx} y={-cy + 55 * k} textAnchor="middle" fontSize={165 * k} fontWeight="bold" fill={stroke}>
              {mark}
            </text>
          </g>
        );
      })}
      {pins.map(({ issue, x, y }) => (
        <g
          key={issue.id}
          className={placing ? "pointer-events-none" : "cursor-pointer"}
          onClick={(e) => {
            e.stopPropagation();
            onPinClick?.(issue);
          }}
        >
          <title>{`${issue.number} ${issue.title} — ${ISSUE_STATUS_LABEL[issue.status]}`}</title>
          {issue.id === highlightIssueId && (
            <circle cx={x} cy={-y} r={420 * k} fill="none" stroke="var(--color-ink)" strokeWidth={50 * k} />
          )}
          <circle cx={x} cy={-y} r={250 * k} fill={ISSUE_PIN_COLOR[issue.status]} stroke="var(--color-surface)" strokeWidth={50 * k} />
          <text x={x} y={-y + 80 * k} textAnchor="middle" fontSize={220 * k} fontWeight="bold" fill="var(--color-surface)">
            {issue.id}
          </text>
        </g>
      ))}
    </svg>
  );
}
