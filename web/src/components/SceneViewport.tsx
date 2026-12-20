import "@google/model-viewer";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Box, Compass, Layers, MapPinPlus, Smartphone } from "lucide-react";
import React, { Suspense, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  ISSUE_PIN_COLOR,
  ISSUE_STATUS_LABEL,
  NewIssueSheet,
  isActiveIssue,
} from "@/components/issues";
import { ElementCard } from "@/components/ElementCard";
import { Badge, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { ROOM_LABELS } from "@/lib/rooms";
import type {
  EhSectionResponse,
  GeometryStatusResponse,
  IssueLocation,
  IssueSummary,
} from "@/types/api";

/** Openings (and rooms, for taps inside walls) closer than this are taken as the place. */
const OPENING_SNAP_MM = 700;

const LazyPascalCanvas = React.lazy(() => import("@/components/PascalWebGpuCanvas"));

class ViewerErrorBoundary extends React.Component<
  { fallback: React.ReactNode; children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { fallback: React.ReactNode; children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return this.props.fallback;
    }
    return this.props.children;
  }
}


function polyToPath(poly: { ext: [number, number][]; holes: [number, number][][] }): string {
  const ring = (pts: [number, number][]) => {
    if (!pts.length) return "";
    return `M ${pts[0][0]} ${-pts[0][1]} ` + pts.slice(1).map((p) => `L ${p[0]} ${-p[1]}`).join(" ") + " Z";
  };
  return [ring(poly.ext), ...(poly.holes || []).map(ring)].filter(Boolean).join(" ");
}

type Opening = EhSectionResponse["openings"][number];

function openingMark(op: Opening): string {
  const num = op.name.split("_").pop()?.replace(/^0/, "") ?? "";
  return op.kind === "IfcWindow" ? `О${num}` : `Д${num}`;
}

function openingCenter(op: Opening): [number, number] {
  const [x0, y0, x1, y1] = op.bbox;
  return [(x0 + x1) / 2, (y0 + y1) / 2];
}

/** Resolves a tapped plan point (model mm) to room + nearest opening. */
function locateOnPlan(section: EhSectionResponse, x: number, y: number): Partial<IssueLocation> {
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
function pinPosition(issue: IssueSummary, section: EhSectionResponse): [number, number] | null {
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

interface SceneViewportProps {
  geometry?: GeometryStatusResponse;
  ehSection?: EhSectionResponse;
  selectedRoom: number | null;
  onSelectRoom: (roomNum: number | null) => void;
  /** Issue to emphasise (e.g. opened from an issue card via "Показать на плане"). */
  highlightIssueId?: number | null;
  /** Opening mark whose element card is open (controlled, so tables can open it too). */
  selectedElement?: string | null;
  onSelectElement?: (mark: string | null) => void;
}

export function SceneViewport({
  geometry,
  ehSection,
  selectedRoom,
  onSelectRoom,
  highlightIssueId = null,
  selectedElement = null,
  onSelectElement,
}: SceneViewportProps) {
  const navigate = useNavigate();
  const svgRef = useRef<SVGSVGElement>(null);
  const [placing, setPlacing] = useState(false);
  const [draftLocation, setDraftLocation] = useState<Partial<IssueLocation> | null>(null);
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const [scope, setScope] = useState<"eh" | "site">("eh");
  const [mode, setMode] = useState<"2d" | "pascal" | "mobile">("2d");
  const [pascalError, setPascalError] = useState<string | null>(null);

  const hasWebGpu = useMemo(
    () => typeof navigator !== "undefined" && "gpu" in navigator,
    [],
  );

  const activeGlb =
    scope === "eh" && geometry?.preview_eh_glb_url
      ? geometry.preview_eh_glb_url
      : geometry?.preview_glb_url ?? null;

  const openingStatusMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const rec of ehSection?.opening_records ?? []) {
      if (rec.element_name) {
        map.set(rec.element_name, rec.status);
      }
    }
    return map;
  }, [ehSection]);

  const pins = useMemo(() => {
    if (!ehSection) return [];
    return (issuesQ.data ?? [])
      .filter((issue) => isActiveIssue(issue) || issue.id === highlightIssueId)
      .flatMap((issue) => {
        const pos = pinPosition(issue, ehSection);
        return pos ? [{ issue, x: pos[0], y: pos[1] }] : [];
      });
  }, [issuesQ.data, ehSection, highlightIssueId]);

  const selectedRecord =
    ehSection?.opening_records.find((rec) => rec.mark === selectedElement) ?? null;

  function newIssueForElement(mark: string) {
    const op = ehSection?.openings.find((o) => openingMark(o) === mark);
    const rec = ehSection?.opening_records.find((r) => r.mark === mark);
    const [x, y] = op ? openingCenter(op) : [null, null];
    setDraftLocation({
      room_num: rec?.room_nums[0] ?? null,
      element_mark: mark,
      plan_x_mm: x,
      plan_y_mm: y,
    });
  }

  function handlePlanClick(e: React.MouseEvent<SVGSVGElement>) {
    if (!placing || !ehSection || !svgRef.current) return;
    const ctm = svgRef.current.getScreenCTM();
    if (!ctm) return;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
    setDraftLocation(locateOnPlan(ehSection, pt.x, -pt.y));
    setPlacing(false);
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            variant={mode === "2d" ? "default" : "outline"}
            onClick={() => setMode("2d")}
          >
            <Compass className="size-3.5" />
            2D срез (+1200 мм)
          </Button>
          <Button
            size="sm"
            variant={mode === "pascal" ? "default" : "outline"}
            onClick={() => {
              setPascalError(null);
              setMode("pascal");
            }}
          >
            <Layers className="size-3.5" />
            Pascal 3D (WebGPU)
          </Button>
          <Button
            size="sm"
            variant={mode === "mobile" ? "default" : "outline"}
            onClick={() => setMode("mobile")}
          >
            <Smartphone className="size-3.5" />
            Мобильный 3D (GLB)
          </Button>
        </div>

        {mode !== "2d" && (
          <div className="flex items-center gap-1.5">
            <Button
              size="sm"
              variant={scope === "eh" ? "secondary" : "ghost"}
              onClick={() => setScope("eh")}
            >
              Старый дом EH
            </Button>
            <Button
              size="sm"
              variant={scope === "site" ? "secondary" : "ghost"}
              onClick={() => setScope("site")}
            >
              Вся усадьба
            </Button>
          </div>
        )}
      </div>

      {mode === "2d" && (
        <div className="overflow-hidden rounded-xl border border-stone-200 bg-white p-3">
          {ehSection && ehSection.wall_polys.length > 0 ? (
            <>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <Button
                  size="sm"
                  variant={placing ? "default" : "outline"}
                  onClick={() => setPlacing((v) => !v)}
                  aria-pressed={placing}
                >
                  <MapPinPlus className="size-3.5" />
                  {placing ? "Нажмите на место на плане… (отмена)" : "Поставить замечание"}
                </Button>
                {pins.length > 0 && (
                  <span className="text-xs text-stone-600">
                    Замечаний на плане: {pins.length} ·{" "}
                    <span className="font-semibold" style={{ color: ISSUE_PIN_COLOR.open }}>
                      ● открыто
                    </span>{" "}
                    <span className="font-semibold" style={{ color: ISSUE_PIN_COLOR.proposed }}>
                      ● предложение
                    </span>
                  </span>
                )}
              </div>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-stone-600">
                <span>
                  Нажмите на помещение, чтобы отфильтровать таблицу, на проём — чтобы открыть его карточку ·{" "}
                  <span className="font-semibold text-amber-700">оранжевые</span> — sketchup,{" "}
                  <span className="font-semibold text-emerald-700">зелёные</span> — замер
                </span>
                {selectedRoom !== null && (
                  <button
                    type="button"
                    onClick={() => onSelectRoom(null)}
                    className="font-semibold text-slate-900 underline"
                  >
                    Показать все помещения
                  </button>
                )}
              </div>
              <svg
                ref={svgRef}
                viewBox="12200 -11400 15200 12400"
                className={`h-[380px] w-full rounded-lg bg-stone-50 ${placing ? "cursor-crosshair ring-2 ring-slate-900" : ""}`}
                role="img"
                aria-label="Интерактивный план Старого дома EH"
                onClick={handlePlanClick}
              >
                {ehSection.rooms.map((rm) => {
                  const [x0, y0, x1, y1] = rm.bounds;
                  const active = selectedRoom === rm.num;
                  return (
                    <g
                      key={rm.num}
                      className="cursor-pointer"
                      onClick={() => {
                        if (!placing) onSelectRoom(active ? null : rm.num);
                      }}
                    >
                      <rect
                        x={x0}
                        y={-y1}
                        width={x1 - x0}
                        height={y1 - y0}
                        fill={active ? "#dbeafe" : rm.num === 6 ? "#fef2f2" : "#f8fafc"}
                        stroke={active ? "#1d4ed8" : "#cbd5e1"}
                        strokeWidth={active ? 55 : 18}
                      />
                      <text
                        x={rm.center[0]}
                        y={-rm.center[1] - 120}
                        textAnchor="middle"
                        fontSize={rm.num === 4 || rm.num === 6 || rm.num === 7 ? 200 : 250}
                        fontWeight="bold"
                        fill="#0f172a"
                      >
                        {`пом. ${rm.num}`}
                      </text>
                      <text
                        x={rm.center[0]}
                        y={-rm.center[1] + 150}
                        textAnchor="middle"
                        fontSize={rm.num === 4 || rm.num === 6 || rm.num === 7 ? 150 : 180}
                        fill="#475569"
                      >
                        {`${ROOM_LABELS[rm.num] ?? ""} · ${rm.area_m2} м²`}
                      </text>
                    </g>
                  );
                })}
                {ehSection.wall_polys.map((poly, idx) => (
                  <path
                    key={idx}
                    d={polyToPath(poly)}
                    fill="#cbd5e1"
                    fillRule="evenodd"
                    stroke="#334155"
                    strokeWidth={28}
                  />
                ))}
                {ehSection.openings.map((op) => {
                  const [x0, y0, x1, y1] = op.bbox;
                  const cx = (x0 + x1) / 2;
                  const cy = (y0 + y1) / 2;
                  const w = Math.max(x1 - x0, 260);
                  const h = Math.max(y1 - y0, 260);
                  const status = openingStatusMap.get(op.name) ?? "sketchup";
                  const mark = openingMark(op);
                  const fill =
                    status === "замер"
                      ? "#a7f3d0"
                      : op.kind === "IfcWindow"
                        ? "#fde68a"
                        : "#fed7aa";
                  const stroke =
                    status === "замер"
                      ? "#047857"
                      : op.kind === "IfcWindow"
                        ? "#b45309"
                        : "#c2410c";
                  const selected = selectedElement === mark;
                  return (
                    <g
                      key={op.name}
                      className={placing || !onSelectElement ? undefined : "cursor-pointer"}
                      onClick={(e) => {
                        if (placing || !onSelectElement) return;
                        e.stopPropagation();
                        onSelectElement(mark);
                      }}
                    >
                      <title>{`${mark}: открыть карточку`}</title>
                      {selected && (
                        <rect
                          x={cx - w / 2 - 120}
                          y={-(cy + h / 2) - 120}
                          width={w + 240}
                          height={h + 240}
                          fill="none"
                          stroke="#0f172a"
                          strokeWidth={45}
                        />
                      )}
                      <rect
                        x={cx - w / 2}
                        y={-(cy + h / 2)}
                        width={w}
                        height={h}
                        fill={fill}
                        stroke={stroke}
                        strokeWidth={26}
                      />
                      <text
                        x={cx}
                        y={-cy + 55}
                        textAnchor="middle"
                        fontSize={165}
                        fontWeight="bold"
                        fill={stroke}
                      >
                        {mark}
                      </text>
                    </g>
                  );
                })}
                {pins.map(({ issue, x, y }) => {
                  const highlighted = issue.id === highlightIssueId;
                  return (
                    <g
                      key={issue.id}
                      className={placing ? "pointer-events-none" : "cursor-pointer"}
                      onClick={(e) => {
                        e.stopPropagation();
                        navigate(`/issues/${issue.id}`);
                      }}
                    >
                      <title>{`${issue.number} ${issue.title} — ${ISSUE_STATUS_LABEL[issue.status]}`}</title>
                      {highlighted && (
                        <circle cx={x} cy={-y} r={420} fill="none" stroke="#0f172a" strokeWidth={50} />
                      )}
                      <circle
                        cx={x}
                        cy={-y}
                        r={250}
                        fill={ISSUE_PIN_COLOR[issue.status]}
                        stroke="#ffffff"
                        strokeWidth={50}
                      />
                      <text
                        x={x}
                        y={-y + 80}
                        textAnchor="middle"
                        fontSize={220}
                        fontWeight="bold"
                        fill="#ffffff"
                      >
                        {issue.id}
                      </text>
                    </g>
                  );
                })}
              </svg>
              <ElementCard
                record={selectedRecord}
                issues={issuesQ.data ?? []}
                onClose={() => onSelectElement?.(null)}
                onNewIssue={(rec) => newIssueForElement(rec.mark)}
              />
              <NewIssueSheet
                open={draftLocation !== null}
                onClose={() => setDraftLocation(null)}
                location={draftLocation ?? undefined}
              />
            </>
          ) : (
            <div className="flex h-[320px] items-center justify-center text-sm text-stone-500">
              Сечение eh_section_1200.json ещё не собрано.
            </div>
          )}
        </div>
      )}

      {mode === "pascal" && (
        <div>
          {!activeGlb ? (
            <div className="flex h-[360px] items-center justify-center rounded-xl border border-stone-200 bg-stone-50 text-sm text-stone-500">
              Нет 3D GLB-файла для загрузки в Pascal Viewer.
            </div>
          ) : !hasWebGpu || pascalError ? (
            <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50 p-4">
              <div className="flex items-start gap-2 text-sm text-amber-900">
                <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                <div>
                  <p className="font-semibold">
                    {pascalError
                      ? "Pascal WebGPU вернул ошибку — включён универсальный просмотр"
                      : "Браузер без WebGPU — автоматически включён мобильный GLB-вьювер"}
                  </p>
                  <p className="text-xs text-amber-800">
                    На iPhone/Safari и без аппаратного WebGPU используйте режим «Мобильный 3D (GLB)».
                    {pascalError ? ` (${pascalError})` : ""}
                  </p>
                </div>
              </div>
              <MobileGlbViewer glbUrl={activeGlb} />
            </div>
          ) : (
            <ViewerErrorBoundary
              fallback={
                <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50 p-3">
                  <Badge variant="amber">Fallback: WebGL model-viewer</Badge>
                  <MobileGlbViewer glbUrl={activeGlb} />
                </div>
              }
            >
              <Suspense
                fallback={
                  <div className="flex h-[420px] items-center justify-center rounded-xl border border-stone-200 bg-slate-900 text-sm text-white">
                    Загрузка Pascal 3D Viewer...
                  </div>
                }
              >
                <LazyPascalCanvas glbPath={activeGlb} onRenderError={setPascalError} />
              </Suspense>
            </ViewerErrorBoundary>
          )}
        </div>
      )}

      {mode === "mobile" && (
        activeGlb ? (
          <MobileGlbViewer glbUrl={activeGlb} />
        ) : (
          <div className="flex h-[360px] flex-col items-center justify-center gap-2 rounded-xl border border-stone-200 bg-stone-50 text-sm text-stone-500">
            <Box className="size-6" />
            <span>GLB-превью отсутствует.</span>
          </div>
        )
      )}
    </div>
  );
}

function MobileGlbViewer({ glbUrl }: { glbUrl: string }) {
  return (
    <div className="relative overflow-hidden rounded-xl border border-stone-200 bg-slate-100">
      <model-viewer
        src={glbUrl}
        alt="3D-модель KRK-001"
        camera-controls
        auto-rotate
        shadow-intensity="1"
        style={{ width: "100%", height: "380px" }}
      />
      <div className="pointer-events-none absolute left-3 top-3 rounded-full bg-white/90 px-2.5 py-1 text-xs font-semibold text-stone-800 shadow-xs">
        Touch 3D · GLB
      </div>
    </div>
  );
}
