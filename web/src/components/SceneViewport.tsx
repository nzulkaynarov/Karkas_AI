import "@google/model-viewer";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Box, Compass, Layers, MapPinPlus, Smartphone, Sofa } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { ISSUE_PIN_COLOR, NewIssueSheet } from "@/components/issues";
import { PlanView, activePins, elementLocation } from "@/components/PlanView";
import { ElementCard } from "@/components/ElementCard";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import type {
  EhSectionResponse,
  GeometryStatusResponse,
  IssueLocation,
  PascalAccess,
} from "@/types/api";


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
  const pascalQ = useQuery({ queryKey: ["pascal"], queryFn: () => api.pascal() });
  const pascalHref = pascalUrl(pascalQ.data ?? null, pascalQ.data?.can_edit ? "editor" : "viewer");
  const [scope, setScope] = useState<"eh" | "site">("eh");
  const [mode, setMode] = useState<"2d" | "pascal" | "mobile">("2d");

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
            onClick={() => setMode("pascal")}
          >
            <Layers className="size-3.5" />
            3D-модель (Pascal)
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

        {mode === "mobile" && (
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
                {pascalHref && (
                  <a
                    href={pascalHref}
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 text-sm font-medium text-stone-900 hover:bg-stone-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                  >
                    <Box className="size-3.5" aria-hidden="true" />
                    {pascalQ.data?.can_edit ? "Редактор Pascal" : "3D-модель"}
                  </a>
                )}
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

      {mode === "pascal" && <PascalViewerPane access={pascalQ.data ?? null} />}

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

/**
 * The stock Pascal editor (ГИП) or the project's viewer (everyone else) behind the portal
 * gateway, on its own https port of this host. Null when it is not set up, or on a plain-http
 * page: the gateway shares the sign-in only with the https portal.
 */
function pascalUrl(access: PascalAccess | null, kind: "editor" | "viewer"): string | null {
  if (!access?.available || !access.port || !window.isSecureContext) return null;
  const path = kind === "editor" ? access.editor_path : access.viewer_path;
  return `https://${window.location.hostname}:${access.port}${path}`;
}

/** Pascal's own viewer (`/embed`), as it is: levels, rooms, 2D/3D, walk-through. */
function PascalViewerPane({ access }: { access: PascalAccess | null }) {
  const viewer = pascalUrl(access, "viewer");
  const editor = access?.can_edit ? pascalUrl(access, "editor") : null;
  if (!viewer) {
    return (
      <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>
          {access && !access.available
            ? "3D-модель Pascal на сервере не настроена — сообщите ГИП."
            : "3D-модель открывается только по защищённому адресу портала (https)."}
          {!window.isSecureContext && access?.portal_https_port && (
            <>
              {" "}
              <a
                className="font-medium underline"
                href={`https://${window.location.hostname}:${access.portal_https_port}/model`}
              >
                Открыть портал по https
              </a>
            </>
          )}
        </p>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <iframe
        src={viewer}
        title="3D-модель усадьбы (Pascal)"
        className="h-[560px] w-full rounded-xl border border-stone-200 bg-stone-100"
        allow="fullscreen; xr-spatial-tracking"
      />
      <div className="flex flex-wrap gap-3 text-sm">
        <a className="underline" href={viewer} target="_blank" rel="noreferrer">
          Открыть во весь экран
        </a>
        {editor && (
          <a className="font-medium underline" href={editor}>
            Редактировать в Pascal
          </a>
        )}
      </div>
    </div>
  );
}
