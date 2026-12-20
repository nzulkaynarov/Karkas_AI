import { useScene } from "@pascal-app/core";
import { convertIfcToPascal } from "@pascal-app/ifc-converter";
import { Editor, ItemsPanel, type SceneGraph, showSidebarPanel, useEditor } from "@pascal-app/editor";
import { Footprints, Plane, Sofa } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { api, ApiError } from "@/lib/api";
import type { AuthMe, FurnishingVariantSummary } from "@/types/api";

import { adaptEhScene, addSpawn, applyPlates, keepLevels } from "./ehScene";
import { readPlates } from "./ifcPlates";

/** One variant for now; the API already keeps several (`/api/furnishing/{slug}`). */
const VARIANT = { slug: "main", name: "Основной" };

/** Catalog as a v1 sidebar panel: the editor's open-source build leaves it to the host. */
const ITEMS_PANEL = {
  id: "karkas-items",
  icon: <Sofa className="h-4 w-4" aria-hidden="true" />,
  label: "Предметы",
  component: () => <ItemsPanel showSourceFilter={false} showTagFilters={false} />,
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
      wasmPath: "/pascal-assets/web-ifc/",
    }),
    readPlates(bytes.slice(), "/pascal-assets/web-ifc/"),
    api.getEhSection(),
  ]);
  const graph = scene as unknown as SceneGraph & Parameters<typeof adaptEhScene>[0];
  keepLevels(graph, ["EH_E1"]);
  applyPlates(graph, plates);
  adaptEhScene(graph, section);
  addSpawn(graph, "Гостиная-столовая");
  return graph;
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
  const canSave = useRef(false);

  useEffect(() => {
    api
      .me()
      .then((user) => {
        canSave.current = !user.auth_enabled || user.role === "gip";
        setMe(user);
      })
      .catch(() => setMe(null));
  }, []);

  // Stable: the editor reloads the scene whenever onLoad changes identity.
  const onLoad = useCallback(async (): Promise<SceneGraph | null> => {
    try {
      const index = await api.furnishingIndex();
      setMirror(index.assets_mirror);
      if (index.variants.some((v) => v.slug === VARIANT.slug)) {
        const variant = await api.getFurnishing(VARIANT.slug);
        setSaved(variant);
        return variant.scene as SceneGraph;
      }
      const scene = await baseScene(setStatus);
      setStatus("");
      return scene;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      return null;
    }
  }, []);

  const onSave = useCallback(async (scene: SceneGraph): Promise<void> => {
    if (!canSave.current) return; // view only: nothing leaves the page
    const summary = await api.saveFurnishing(VARIANT.slug, { name: VARIANT.name, scene });
    setSaved(summary);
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
      <p className="font-semibold text-sm">Обставить · Старый дом EH</p>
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
      <p className="text-muted-foreground">
        Прогулка: WASD — идти, мышь — смотреть, Shift — бегом, пробел — прыжок, Ctrl — присесть, E — открыть
        дверь, Esc — выйти. Облёт: пробел/E — вверх, Q — вниз.
      </p>
      {status && <p>{status}</p>}
      {error && (
        <p role="alert" className="rounded bg-red-100 p-2 text-red-900">
          {error}
        </p>
      )}
    </div>
  );

  return (
    <Editor
      projectId="krk-001-eh"
      projectName="Старый дом EH"
      guardAgainstSceneWipe
      sidebarTop={panel}
      onLoad={onLoad}
      onSave={onSave}
      extraSidebarPanels={[ITEMS_PANEL]}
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
