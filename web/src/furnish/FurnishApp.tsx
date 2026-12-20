import { registerCompiledMessages, useScene } from "@pascal-app/core";
import { Editor, ItemsPanel, type SceneGraph, showSidebarPanel, useEditor } from "@pascal-app/editor";
import { Bookmark, Camera, Footprints, Layers, MapPin, Plane, Sofa, Wrench } from "lucide-react";
import { useViewer } from "@pascal-app/viewer";
import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { ApiError, api } from "@/lib/api";
import type { AuthMe, FurnishingVariantSummary, FurnishPhoto } from "@/types/api";

import { captureFrame, onFrameCaptured } from "./capture";
import { EngineeringPanel, setEngineeringRights } from "./EngineeringPanel";
import { russianCatalog } from "./catalogRu";
import type { SceneGraphLike } from "./ehScene";
import { applyOverlay, extractOverlay, type FurnishOverlay, isOverlay, mergeUnplaced } from "./furnishOverlay";
import pascalRu from "./i18n/pascal-ru.json";
import { photoCamera } from "./photo";
import { IssuePins, pinStore } from "./issuePins";
import { IssuesPanel } from "./IssuesPanel";
import { hiddenNodeIds, type LayerNode } from "./layers";
import { LayerVisibility, layerStore } from "./LayerVisibility";
import { stripSiteContext } from "./siteContext";
import { ViewPanel } from "./ViewPanel";
import { setViewRights, ViewsPanel } from "./ViewsPanel";

// Russian for the whole editor: Pascal's own message catalog, translated (3962 messages).
registerCompiledMessages("ru", "", pascalRu as unknown as Parameters<typeof registerCompiledMessages>[2]);

/** One variant for now; the API already keeps several (`/api/furnishing/{slug}`). */
const VARIANT = { slug: "main", name: "Основной" };
// `/furnish?probe=1`: the trial scene (EH built by Pascal's own commands from the measurement
// table), without the plot underlay and the saved items; nothing is saved from it.
const PROBE = typeof window !== "undefined" && new URLSearchParams(window.location.search).has("probe");
const PROJECT_ID = "krk-001-eh";
/** Photo frame: Full HD 16:9, the editor's standard capture. */
const PHOTO_SIZE = { w: 1920, h: 1080 };

const QUALITY_LABEL: Record<FurnishPhoto["quality"], string> = {
  fast: "быстро, секунды",
  high: "качественно, минуты",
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

/** The trades' tools (Pascal's engineering runs and catalog devices), by trade. */
const ENGINEERING_PANEL = {
  id: "karkas-engineering",
  icon: <Wrench className="h-4 w-4" aria-hidden="true" />,
  label: "Инженерия",
  component: EngineeringPanel,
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

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
}

export function FurnishApp() {
  const [me, setMe] = useState<AuthMe | null | undefined>(undefined);
  const [saved, setSaved] = useState<FurnishingVariantSummary | null>(null);
  const [mirror, setMirror] = useState(true);
  const [secureUrl, setSecureUrl] = useState<string | null>(null);
  const [httpsPort, setHttpsPort] = useState<number | null>(null);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [placementNote, setPlacementNote] = useState("");
  /** Items of the variant the current model has no place for: kept for the next save. */
  const unplaced = useRef<FurnishOverlay | null>(null);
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
        // On an insecure page the editor cannot build the house: nothing is saved from there.
        canSave.current = INSECURE_PAGE || PROBE ? false : !user.auth_enabled || user.role === "gip";
        canPhoto.current = !user.auth_enabled || user.role === "gip" || user.role === "foreman";
        setViewRights(canPhoto.current, user.name, user.role);
        setEngineeringRights(canSave.current);
        pinStore.update({ canCreate: !user.auth_enabled || user.role !== "guest" });
        setMe(user);
      })
      .catch((exc) => {
        // Not signed in (e.g. first visit on the https address): sign in, then come back.
        if (exc instanceof ApiError && exc.status === 401) {
          window.location.replace(`/?next=${encodeURIComponent("/furnish")}`);
          return;
        }
        setMe(null);
      });
  }, []);

  // Stable: the editor reloads the scene whenever onLoad changes identity.
  // The house and the plot are built on the server from the current models (furnish_base);
  // the variant holds only the items people placed, laid on that house by IFC names.
  const onLoad = useCallback(async (): Promise<SceneGraph | null> => {
    try {
      setStatus("Получаю сцену дома и участка с сервера…");
      const [index, base] = await Promise.all([
        api.furnishingIndex(),
        PROBE ? api.furnishProbe() : api.furnishBase(),
      ]);
      setMirror(index.assets_mirror);
      setSecureUrl(index.secure_url);
      setHttpsPort(index.https_port);
      const scene = base.scene as unknown as SceneGraph & SceneGraphLike;
      if (!PROBE && index.variants.some((v) => v.slug === VARIANT.slug)) {
        const variant = await api.getFurnishing(VARIANT.slug);
        setSaved(variant);
        // (variants saved before the house came from the server hold a whole scene)
        const overlay = isOverlay(variant.scene)
          ? variant.scene
          : extractOverlay(stripSiteContext(variant.scene as unknown as SceneGraphLike));
        const report = applyOverlay(scene, overlay);
        unplaced.current = report.unplacedNames.length ? report.unplaced : null;
        setPlacementNote(
          report.unplacedNames.length
            ? `В текущей модели дома нет места для: ${report.unplacedNames.join(", ")} (их стена или помещение изменились). Они сохранены в варианте, но не показаны.`
            : "",
        );
      }
      setStatus("");
      return scene;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      return null;
    }
  }, []);

  const onSave = useCallback(async (scene: SceneGraph): Promise<void> => {
    if (!canSave.current) return; // view only: nothing leaves the page
    // Only the items: the house and the plot always come from the current models.
    const overlay = mergeUnplaced(extractOverlay(scene as unknown as SceneGraphLike), unplaced.current);
    const summary = await api.saveFurnishing(VARIANT.slug, {
      name: VARIANT.name,
      scene: overlay as unknown as SceneGraph,
    });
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

  // Kept short: on a laptop screen the editor's own panels below it must stay in view.
  const button =
    "inline-flex items-center gap-1.5 rounded-md border border-border px-2 py-1 font-medium hover:bg-accent focus-visible:outline-none focus-visible:ring-2";
  const panel = (
    <div className="space-y-1.5 border-b border-border/60 px-3 py-2 text-xs leading-snug">
      <div className="flex items-baseline justify-between gap-2">
        <p className="font-semibold text-sm">Обставить · дом EH</p>
        <a href="/" className="shrink-0 underline">
          ← Karkas Desk
        </a>
      </div>
      <p role="status" className="text-muted-foreground">
        {PROBE ? "Проба: дом собран командами Pascal по таблице обмеров" : `Вариант «${VARIANT.name}», черновик`} ·{" "}
        {PROBE
          ? "только просмотр"
          : INSECURE_PAGE
          ? "сохранение отключено: незащищённый адрес"
          : !canSave.current
            ? "только просмотр, сохраняет ГИП"
            : saved
              ? `сохранено ${formatTime(saved.saved_at)}`
              : "ещё не сохранялся"}
      </p>
      {saved?.model_changed && (
        <p role="alert" className="rounded bg-amber-100 p-2 text-amber-900">
          Модель дома обновилась после сохранения варианта: дом показан по новой модели, предметы
          стоят на прежних стенах — проверьте их у изменённых стен и проёмов.
        </p>
      )}
      {!mirror && (
        <p role="alert" className="rounded bg-amber-100 p-2 text-amber-900">
          Каталог не скачан на сервер: запустите scripts/mirror_pascal_assets.py.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        <button type="button" onClick={() => startWalkthrough("walk")} className={button}>
          <Footprints className="h-3.5 w-3.5" aria-hidden="true" />
          Прогулка
        </button>
        <button type="button" onClick={() => startWalkthrough("drone")} className={button}>
          <Plane className="h-3.5 w-3.5" aria-hidden="true" />
          Облёт
        </button>
        {canPhoto.current && (
          <>
            <button
              type="button"
              onClick={() => void shootPhoto()}
              title="Blender на сервере отрисует текущий вид реалистично"
              className="inline-flex items-center gap-1.5 rounded-md bg-foreground px-2 py-1 font-medium text-background hover:opacity-90 focus-visible:outline-none focus-visible:ring-2"
            >
              <Camera className="h-3.5 w-3.5" aria-hidden="true" />
              Фото
            </button>
            <label className="inline-flex min-w-0 items-center">
              <span className="sr-only">Качество фото</span>
              <select
                value={quality}
                onChange={(e) => setQuality(e.target.value as FurnishPhoto["quality"])}
                className="max-w-[9.5rem] truncate rounded border border-border bg-background px-1 py-1"
              >
                {(Object.keys(QUALITY_LABEL) as FurnishPhoto["quality"][]).map((q) => (
                  <option key={q} value={q}>
                    {QUALITY_LABEL[q]}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
      </div>
      {photoNote && <p role="status">{photoNote}</p>}
      {photos.length > 0 && (
        <ul className="grid grid-cols-3 gap-1" aria-label="Фото сцены">
          {photos.slice(0, 3).map((p) => (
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
              <p className="truncate px-1" title={p.error ?? undefined}>
                {formatTime(p.requested_at)}
              </p>
            </li>
          ))}
        </ul>
      )}
      <details className="text-muted-foreground">
        <summary className="cursor-pointer select-none hover:text-foreground">Подсказки</summary>
        <div className="mt-1 space-y-1">
          <p>Модель дома (01_BASE_GEOMETRY) от варианта не меняется: в нём только расставленные предметы.</p>
          <p>
            Прогулка: WASD — идти, мышь — смотреть, Shift — бегом, пробел — прыжок, Ctrl — присесть, E — открыть
            дверь, Esc — выйти. Облёт: пробел/E — вверх, Q — вниз.
          </p>
          <p>
            «Фото»: Blender на сервере отрисует текущий вид; скрытые слои и сечение на фото не попадут. На прогулке
            сначала P — освободить курсор.
          </p>
        </div>
      </details>
      {status && <p>{status}</p>}
      {placementNote && (
        <p role="alert" className="rounded bg-amber-100 p-2 text-amber-900">
          {placementNote}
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
    <>
      {INSECURE_PAGE && <InsecurePageNotice secureUrl={secureUrl} httpsPort={httpsPort} />}
      <Editor
      projectId={PROJECT_ID}
      projectName="Старый дом EH"
      guardAgainstSceneWipe
      sidebarTop={panel}
      onLoad={onLoad}
      onSave={onSave}
      locale="ru"
      extraSidebarPanels={[ITEMS_PANEL, ENGINEERING_PANEL, VIEW_PANEL, VIEWS_PANEL, ISSUES_PANEL]}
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
    </>
  );
}

/**
 * The editor builds walls, floors and openings only on a secure page (https, or this computer's
 * own localhost): over plain http on a network address the browser withholds what it needs and the
 * scene stays empty. Say so and point to the https address instead of showing an empty scene.
 */
const INSECURE_PAGE = typeof window !== "undefined" && !window.isSecureContext;

function InsecurePageNotice({ secureUrl, httpsPort }: { secureUrl: string | null; httpsPort: number | null }) {
  // The same address over https (the server's own certificate), unless a public one is set.
  const base = secureUrl ?? (httpsPort ? `https://${window.location.hostname}:${httpsPort}` : null);
  const target = base ? `${base.replace(/\/$/, "")}/furnish` : null;
  return (
    <div
      role="alert"
      className="fixed top-4 right-4 z-[1000] w-[min(calc(100vw-2rem),560px)] rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950 text-sm shadow-lg"
    >
      <p className="font-semibold">3D-сцена открывается только по защищённому адресу</p>
      <p className="mt-1">
        Эта страница открыта по http: браузер не даёт редактору построить дом, сцена пустая, сохранение отключено.
      </p>
      {target ? (
        <>
          <a
            href={target}
            className="mt-3 inline-flex min-h-[40px] items-center rounded-lg bg-amber-900 px-4 font-medium text-white hover:bg-amber-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500"
          >
            Открыть по https
          </a>
          {!secureUrl && (
            <p className="mt-3 text-amber-900 text-xs leading-relaxed">
              Сертификат выдан самим сервером, поэтому браузер один раз предупредит. Safari: «Показать подробности» →
              «посетить этот веб-сайт». Чтобы предупреждения не было, установите на это устройство{" "}
              <a href="/karkas-ca.crt" className="font-medium underline">
                сертификат сервера
              </a>{" "}
              и включите доверие к нему: на Mac — двойной щелчок, в «Связке ключей» «Доверять всегда»; на iPhone —
              «Настройки» → «Профиль загружен» → «Установить», затем «Основные» → «Об этом устройстве» →
              «Доверие сертификатам».
            </p>
          )}
        </>
      ) : (
        <p className="mt-2">Защищённый адрес (https) ещё не настроен — сообщите ГИП.</p>
      )}
    </div>
  );
}
