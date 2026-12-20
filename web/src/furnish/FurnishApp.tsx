import { registerCompiledMessages, useScene } from "@pascal-app/core";
import { convertIfcToPascal } from "@pascal-app/ifc-converter";
import { Editor, ItemsPanel, type SceneGraph, showSidebarPanel, useEditor } from "@pascal-app/editor";
import { Bookmark, Camera, Footprints, Layers, MapPin, Plane, Sofa } from "lucide-react";
import { useViewer } from "@pascal-app/viewer";
import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { api, ApiError } from "@/lib/api";
import type { AuthMe, FurnishingVariantSummary, FurnishPhoto } from "@/types/api";

import { captureFrame, onFrameCaptured } from "./capture";
import { russianCatalog } from "./catalogRu";
import { adaptEhScene, addPassages, addSpawn, applyPlates, keepLevels } from "./ehScene";
import pascalRu from "./i18n/pascal-ru.json";
import { readPlates } from "./ifcPlates";
import { photoCamera } from "./photo";
import { IssuePins, pinStore } from "./issuePins";
import { IssuesPanel } from "./IssuesPanel";
import { hiddenNodeIds, type LayerNode } from "./layers";
import { LayerVisibility, layerStore } from "./LayerVisibility";
import { addSiteContext, readSiteMeshes, stripSiteContext } from "./siteContext";
import { ViewPanel } from "./ViewPanel";
import { setViewRights, ViewsPanel } from "./ViewsPanel";

// Russian for the whole editor: Pascal's own message catalog, translated (3962 messages).
registerCompiledMessages("ru", "", pascalRu as unknown as Parameters<typeof registerCompiledMessages>[2]);

/** One variant for now; the API already keeps several (`/api/furnishing/{slug}`). */
const VARIANT = { slug: "main", name: "Основной" };
const WASM = "/pascal-assets/web-ifc/";
const PROJECT_ID = "krk-001-eh";
/** Photo frame: Full HD 16:9, the editor's standard capture. */
const PHOTO_SIZE = { w: 1920, h: 1080 };
/** The furnished building; the rest of the plot comes from the site model as context. */
const FURNISHED_BUILDING = "EH";

const QUALITY_LABEL: Record<FurnishPhoto["quality"], string> = {
  fast: "быстро — видеокарта, секунды",
  high: "максимум — Cycles, минуты",
};
const PHOTO_STATUS: Record<FurnishPhoto["status"], string> = {
  queued: "в очереди",
  rendering: "рендер…",
  done: "готово",
  failed: "ошибка",
};

/** Catalog as a v1 sidebar panel: the editor's open-source build leaves it to the host. */
const ITEMS_PANEL = {
  id: "karkas-items",
  icon: <Sofa className="h-4 w-4" aria-hidden="true" />,
  label: "Предметы",
  component: () => <ItemsPanel items={russianCatalog()} showSourceFilter={false} showTagFilters={false} />,
};

/** View settings: layers by trade, walls, section cut, 2D plan. Open to every role. */
const VIEW_PANEL = {
  id: "karkas-view",
  icon: <Layers className="h-4 w-4" aria-hidden="true" />,
  label: "Вид",
  component: ViewPanel,
};

/** Saved views of the team: camera + view settings under a name. */
const VIEWS_PANEL = {
  id: "karkas-views",
  icon: <Bookmark className="h-4 w-4" aria-hidden="true" />,
  label: "Виды",
  component: ViewsPanel,
};

/** Issues pinned in 3D, in the portal's tracker. */
const ISSUES_PANEL = {
  id: "karkas-issues",
  icon: <MapPin className="h-4 w-4" aria-hidden="true" />,
  label: "Замечания",
  component: IssuesPanel,
};

/**
 * Walk through the house (or fly as a drone). The editor ships the controller but leaves
 * the entry button to the host; pointer lock must be requested inside the click.
 */
function startWalkthrough(mode: "walk" | "drone"): void {
  flushSync(() => {
    const editor = useEditor.getState();
    editor.setFirstPersonMovementMode(mode);
    editor.setFirstPersonMode(true);
  });
  const canvas = document.querySelector<HTMLCanvasElement>("[data-pascal-viewer-3d] canvas");
  if (!canvas) return;
  canvas.tabIndex = -1;
  canvas.focus({ preventScroll: true });
  void Promise.resolve(canvas.requestPointerLock?.()).catch(() => {
    // the browser refuses a re-lock right after an unlock: a click on the scene retries
  });
}

/** The house as the model holds it: dream_home.ifc converted in the browser, then adapted. */
async function baseScene(onProgress: (text: string) => void): Promise<SceneGraph> {
  onProgress("Читаю модель дома…");
  const res = await fetch("/api/geometry/files/dream_home.ifc", { credentials: "same-origin" });
  if (!res.ok) throw new ApiError(`Модель дома недоступна (HTTP ${res.status})`, res.status);
  const bytes = new Uint8Array(await res.arrayBuffer());
  const [scene, plates, section] = await Promise.all([
    convertIfcToPascal(bytes, (message, percent) => onProgress(`${message} ${Math.round(percent)}%`), {
      wasmPath: WASM,
    }),
    readPlates(bytes.slice(), WASM),
    api.getEhSection(),
  ]);
  const graph = scene as unknown as SceneGraph & Parameters<typeof adaptEhScene>[0];
  keepLevels(graph, ["EH_E1"]);
  applyPlates(graph, plates);
  adaptEhScene(graph, section);
  addPassages(graph, section);
  addSpawn(graph, "Гостиная-столовая");
  return graph;
}

/** The rest of the plot (other buildings, yard, plants) from the site model, as meshes. */
async function siteMeshes() {
  const res = await fetch("/api/geometry/files/yangibazar.ifc", { credentials: "same-origin" });
  if (!res.ok) throw new ApiError(`Модель участка недоступна (HTTP ${res.status})`, res.status);
  return readSiteMeshes(new Uint8Array(await res.arrayBuffer()), WASM);
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
}

export function FurnishApp() {
  const [me, setMe] = useState<AuthMe | null | undefined>(undefined);
  const [saved, setSaved] = useState<FurnishingVariantSummary | null>(null);
  const [mirror, setMirror] = useState(true);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [siteNote, setSiteNote] = useState("");
  const [photos, setPhotos] = useState<FurnishPhoto[]>([]);
  const [quality, setQuality] = useState<FurnishPhoto["quality"]>("fast");
  const [photoNote, setPhotoNote] = useState("");
  const canSave = useRef(false);
  const canPhoto = useRef(false);
  const qualityRef = useRef(quality);
  qualityRef.current = quality;

  useEffect(() => {
    api
      .me()
      .then((user) => {
        canSave.current = !user.auth_enabled || user.role === "gip";
        canPhoto.current = !user.auth_enabled || user.role === "gip" || user.role === "foreman";
        setViewRights(canPhoto.current, user.name, user.role);
        pinStore.update({ canCreate: !user.auth_enabled || user.role !== "guest" });
        setMe(user);
      })
      .catch(() => setMe(null));
  }, []);

  // Stable: the editor reloads the scene whenever onLoad changes identity.
  const onLoad = useCallback(async (): Promise<SceneGraph | null> => {
    try {
      const site = siteMeshes().catch((exc: unknown) => {
        setSiteNote(`Участок не показан: ${exc instanceof Error ? exc.message : String(exc)}`);
        return [];
      });
      const index = await api.furnishingIndex();
      setMirror(index.assets_mirror);
      let scene: SceneGraph;
      if (index.variants.some((v) => v.slug === VARIANT.slug)) {
        const variant = await api.getFurnishing(VARIANT.slug);
        setSaved(variant);
        // (variants saved before the site context came in never hold it; strip anyway)
        scene = stripSiteContext(variant.scene as SceneGraph & Parameters<typeof stripSiteContext>[0]);
        // (variants saved before open passages came in hold those walls solid)
        addPassages(scene as SceneGraph & Parameters<typeof addPassages>[0], await api.getEhSection());
      } else {
        scene = await baseScene(setStatus);
      }
      setStatus("Добавляю участок…");
      addSiteContext(scene as Parameters<typeof addSiteContext>[0], await site, [FURNISHED_BUILDING]);
      setStatus("");
      return scene;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      return null;
    }
  }, []);

  const onSave = useCallback(async (scene: SceneGraph): Promise<void> => {
    if (!canSave.current) return; // view only: nothing leaves the page
    // The plot around the house is a reference to the base model, not part of the variant.
    const own = stripSiteContext(scene as SceneGraph & Parameters<typeof stripSiteContext>[0]);
    const summary = await api.saveFurnishing(VARIANT.slug, { name: VARIANT.name, scene: own });
    setSaved(summary);
  }, []);

  // Photos: list once, then follow the ones still rendering.
  const pending = photos.some((p) => p.status === "queued" || p.status === "rendering");
  useEffect(() => {
    if (!me) return;
    let stop = false;
    const refresh = () =>
      api
        .furnishPhotos()
        .then((list) => !stop && setPhotos(list))
        .catch(() => undefined);
    void refresh();
    if (!pending) return () => void (stop = true);
    const timer = window.setInterval(refresh, 2000);
    return () => {
      stop = true;
      window.clearInterval(timer);
    };
  }, [me, pending]);

  /** «Фото»: the frame's camera, the scene as exported and what the page hides go to Blender. */
  const shootPhoto = useCallback(async () => {
    if (!canPhoto.current) return;
    try {
      setPhotoNote("Снимаю вид…");
      const { shot } = await captureFrame(PHOTO_SIZE);
      setPhotoNote("Готовлю сцену для Blender…");
      // (the walk start marker is an editor helper, not part of the house)
      const exported = await useEditor.getState().modelExport?.("glb", {
        download: false,
        excludedNodeTypes: ["spawn"],
      });
      if (!exported) throw new Error("Редактор не выдал сцену.");
      // The export holds every node; Blender leaves out the hidden layers and cuts the section.
      const nodes = useScene.getState().nodes as unknown as Record<string, LayerNode>;
      const viewer = useViewer.getState();
      const camera = {
        ...photoCamera(shot),
        hidden_ids: [...hiddenNodeIds(nodes, layerStore.get())],
        section: {
          enabled: viewer.sectionEnabled,
          axis: viewer.sectionAxis,
          position: viewer.sectionPosition,
          flipped: viewer.sectionFlipped,
        },
      };
      setPhotoNote("Отправляю на сервер…");
      const photo = await api.requestFurnishPhoto(exported.blob, camera, qualityRef.current, VARIANT.slug);
      setPhotos((list) => [photo, ...list.filter((p) => p.id !== photo.id)]);
      setPhotoNote("");
    } catch (exc) {
      setPhotoNote(`Фото не отправлено: ${exc instanceof Error ? exc.message : String(exc)}`);
    }
  }, []);

  if (me === undefined) return <p className="p-6 text-sm">Загрузка…</p>;
  if (me === null) {
    return (
      <p className="p-6 text-sm">
        Нужно войти в Karkas Desk. <a className="underline" href="/">Перейти ко входу</a>
      </p>
    );
  }

  const panel = (
    <div className="space-y-2 border-b border-border/60 p-3 text-xs leading-relaxed">
      <a href="/" className="font-medium underline">
        ← Karkas Desk
      </a>
      <p className="font-semibold text-sm">Обставить · Старый дом EH на участке</p>
      <p>
        Вариант «{VARIANT.name}» — черновик расстановки. Модель дома (01_BASE_GEOMETRY) от него не меняется.
      </p>
      <p role="status">
        {!canSave.current
          ? "Только просмотр: сохраняет ГИП."
          : saved
            ? `Сохранено ${formatTime(saved.saved_at)} · ${saved.saved_by}`
            : "Ещё не сохранялся."}
      </p>
      {saved?.model_changed && (
        <p role="alert" className="rounded bg-amber-100 p-2 text-amber-900">
          Модель дома изменилась после сохранения варианта: проверьте предметы у изменённых стен и проёмов.
        </p>
      )}
      {!mirror && (
        <p role="alert" className="rounded bg-amber-100 p-2 text-amber-900">
          Каталог не скачан на сервер: запустите scripts/mirror_pascal_assets.py.
        </p>
      )}
      <div className="flex flex-wrap gap-2 pt-1">
        <button
          type="button"
          onClick={() => startWalkthrough("walk")}
          className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 font-medium hover:bg-accent focus-visible:outline-none focus-visible:ring-2"
        >
          <Footprints className="h-3.5 w-3.5" aria-hidden="true" />
          Прогулка
        </button>
        <button
          type="button"
          onClick={() => startWalkthrough("drone")}
          className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 font-medium hover:bg-accent focus-visible:outline-none focus-visible:ring-2"
        >
          <Plane className="h-3.5 w-3.5" aria-hidden="true" />
          Облёт
        </button>
      </div>
      {canPhoto.current && (
        <div className="space-y-1.5 rounded-md border border-border p-2">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void shootPhoto()}
              className="inline-flex items-center gap-1.5 rounded-md bg-foreground px-2.5 py-1.5 font-medium text-background hover:opacity-90 focus-visible:outline-none focus-visible:ring-2"
            >
              <Camera className="h-3.5 w-3.5" aria-hidden="true" />
              Фото
            </button>
            <label className="inline-flex items-center gap-1">
              <span className="sr-only">Качество фото</span>
              <select
                value={quality}
                onChange={(e) => setQuality(e.target.value as FurnishPhoto["quality"])}
                className="rounded border border-border bg-background px-1 py-1"
              >
                {(Object.keys(QUALITY_LABEL) as FurnishPhoto["quality"][]).map((q) => (
                  <option key={q} value={q}>
                    {QUALITY_LABEL[q]}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p className="text-muted-foreground">
            Выберите вид и нажмите «Фото»: Blender на сервере отрисует его реалистично. На прогулке сначала P — освободить
            курсор. Скрытые слои и сечение на фото тоже не попадут.
          </p>
          {photoNote && <p role="status">{photoNote}</p>}
        </div>
      )}
      {photos.length > 0 && (
        <ul className="grid grid-cols-2 gap-1.5" aria-label="Фото сцены">
          {photos.slice(0, 6).map((p) => (
            <li key={p.id} className="overflow-hidden rounded border border-border">
              {p.status === "done" ? (
                <a href={`/api/furnish-photos/${p.id}/photo.png`} target="_blank" rel="noreferrer">
                  <img
                    src={`/api/furnish-photos/${p.id}/photo.png`}
                    alt={`Фото ${formatTime(p.requested_at)}`}
                    className="aspect-video w-full object-cover"
                  />
                </a>
              ) : (
                <div className="flex aspect-video items-center justify-center bg-muted px-1 text-center">
                  {PHOTO_STATUS[p.status]}
                </div>
              )}
              <p className="truncate px-1 py-0.5" title={p.error ?? undefined}>
                {formatTime(p.requested_at)} · {p.status === "done" ? `${p.render_seconds ?? "?"} с` : PHOTO_STATUS[p.status]}
              </p>
            </li>
          ))}
        </ul>
      )}
      <p className="text-muted-foreground">
        Прогулка: WASD — идти, мышь — смотреть, Shift — бегом, пробел — прыжок, Ctrl — присесть, E — открыть
        дверь, Esc — выйти. Облёт: пробел/E — вверх, Q — вниз.
      </p>
      {status && <p>{status}</p>}
      {siteNote && (
        <p role="alert" className="rounded bg-amber-100 p-2 text-amber-900">
          {siteNote}
        </p>
      )}
      {error && (
        <p role="alert" className="rounded bg-red-100 p-2 text-red-900">
          {error}
        </p>
      )}
    </div>
  );

  return (
    <Editor
      projectId={PROJECT_ID}
      projectName="Старый дом EH"
      guardAgainstSceneWipe
      sidebarTop={panel}
      onLoad={onLoad}
      onSave={onSave}
      locale="ru"
      extraSidebarPanels={[ITEMS_PANEL, VIEW_PANEL, VIEWS_PANEL, ISSUES_PANEL]}
      viewerSceneSlot={
        <>
          <LayerVisibility />
          <IssuePins />
        </>
      }
      onThumbnailCapture={onFrameCaptured}
      // Open in the building phase with the catalog shown.
      onLoaderChange={(visible) => {
        if (visible) return;
        // Foreman and guest look at the variant; editing tools stay hidden for them.
        useScene.getState().setReadOnly(!canSave.current);
        useEditor.getState().setPhase("building");
        showSidebarPanel(ITEMS_PANEL.id);
      }}
    />
  );
}
