import "@google/model-viewer";

import { AlertTriangle, Box, Compass, Layers, Smartphone } from "lucide-react";
import React, { Suspense, useMemo, useState } from "react";

import { Badge, Button } from "@/components/ui";
import type { EhSectionResponse, GeometryStatusResponse } from "@/types/api";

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

const ROOM_LABELS: Record<number, string> = {
  1: "Детская",
  2: "Ванная",
  3: "Мастер-спальня",
  4: "Холл",
  5: "Гостиная-столовая",
  6: "Котельная 28кВт",
  7: "Душевая",
  8: "Кухня",
};

function polyToPath(poly: { ext: [number, number][]; holes: [number, number][][] }): string {
  const ring = (pts: [number, number][]) => {
    if (!pts.length) return "";
    return `M ${pts[0][0]} ${-pts[0][1]} ` + pts.slice(1).map((p) => `L ${p[0]} ${-p[1]}`).join(" ") + " Z";
  };
  return [ring(poly.ext), ...(poly.holes || []).map(ring)].filter(Boolean).join(" ");
}

interface SceneViewportProps {
  geometry?: GeometryStatusResponse;
  ehSection?: EhSectionResponse;
  selectedRoom: number | null;
  onSelectRoom: (roomNum: number | null) => void;
}

export function SceneViewport({
  geometry,
  ehSection,
  selectedRoom,
  onSelectRoom,
}: SceneViewportProps) {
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
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-stone-600">
                <span>
                  Кликните на помещение для фильтрации таблицы проёмов ·{" "}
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
                viewBox="12200 -11400 15200 12400"
                className="h-[380px] w-full rounded-lg bg-stone-50"
                role="img"
                aria-label="Интерактивный план Старого дома EH"
              >
                {ehSection.rooms.map((rm) => {
                  const [x0, y0, x1, y1] = rm.bounds;
                  const active = selectedRoom === rm.num;
                  return (
                    <g
                      key={rm.num}
                      className="cursor-pointer"
                      onClick={() => onSelectRoom(active ? null : rm.num)}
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
                  const num = op.name.split("_").pop()?.replace(/^0/, "") ?? "";
                  const mark = op.kind === "IfcWindow" ? `О${num}` : `Д${num}`;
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
                  return (
                    <g key={op.name}>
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
              </svg>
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
