import "@google/model-viewer";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Box, Compass, Layers, MapPinPlus, Smartphone, Sofa } from "lucide-react";
import React, { Suspense, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ISSUE_PIN_COLOR, NewIssueSheet } from "@/components/issues";
import { PlanView, activePins, elementLocation } from "@/components/PlanView";
import { ElementCard } from "@/components/ElementCard";
import { Badge, Button } from "@/components/ui";
import { api } from "@/lib/api";
import type {
  EhSectionResponse,
  GeometryStatusResponse,
  IssueLocation,
} from "@/types/api";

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
  const [placing, setPlacing] = useState(false);
  const [draftLocation, setDraftLocation] = useState<Partial<IssueLocation> | null>(null);
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });
  const furnishQ = useQuery({ queryKey: ["furnishing"], queryFn: () => api.furnishingIndex() });
  const furnishHref = furnishPageUrl(furnishQ.data?.secure_url ?? null, furnishQ.data?.https_port ?? null);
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

  const pins = activePins(ehSection, issuesQ.data ?? [], highlightIssueId);
  const selectedRecord =
    ehSection?.opening_records.find((rec) => rec.mark === selectedElement) ?? null;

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
                {/* Full page load: the furnish editor is a separate entry (furnish.html). */}
                <a
                  href={furnishHref}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 text-sm font-medium text-stone-900 hover:bg-stone-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                >
                  <Sofa className="size-3.5" aria-hidden="true" />
                  Обставить
                </a>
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
                  <span className="font-semibold text-emerald-700">зелёные</span> — размеры проверены,{" "}
                  <span className="font-semibold text-amber-700">пунктир</span> — ещё не обмерено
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
              <PlanView
                section={ehSection}
                issues={issuesQ.data ?? []}
                selectedRoom={selectedRoom}
                selectedElement={selectedElement}
                highlightIssueId={highlightIssueId}
                placing={placing}
                onRoomClick={(num) => onSelectRoom(selectedRoom === num ? null : num)}
                onOpeningClick={onSelectElement ? (mark) => onSelectElement(mark) : undefined}
                onPinClick={(issue) => navigate(`/issues/${issue.id}`)}
                onPlace={(loc) => {
                  setDraftLocation(loc);
                  setPlacing(false);
                }}
              />
              <ElementCard
                record={selectedRecord}
                issues={issuesQ.data ?? []}
                onClose={() => onSelectElement?.(null)}
                onNewIssue={(rec) => setDraftLocation(elementLocation(ehSection, rec.mark))}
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

/**
 * The furnish editor builds the house only on a secure page: from a plain-http portal on a
 * network address go straight to the https one (the login cookie is shared across ports).
 */
function furnishPageUrl(secureUrl: string | null, httpsPort: number | null): string {
  if (window.isSecureContext) return "/furnish";
  if (secureUrl) return `${secureUrl.replace(/\/$/, "")}/furnish`;
  if (httpsPort) return `https://${window.location.hostname}:${httpsPort}/furnish`;
  return "/furnish";
}
