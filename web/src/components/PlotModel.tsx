import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { formatWhen } from "@/components/issues";
import { Button, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { type Camera, cameraFor, wholePlot } from "@/lib/plotCamera";

/**
 * «Модель» → «3D»: the model of the whole plot as it stands today, to turn on the page. The
 * buttons bring the camera to a building; they come from the file of the plot, so a new object
 * adds itself.
 */
export function PlotModel() {
  const sceneQ = useQuery({ queryKey: ["plot-scene"], queryFn: api.getPlotScene });
  const scene = sceneQ.data;
  const url = scene?.model_url;
  const viewer = useRef<HTMLElement>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [camera, setCamera] = useState<Camera>(() => wholePlot(window.innerWidth / window.innerHeight));
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");

  useEffect(() => {
    const el = viewer.current;
    if (!url || !el) return;
    setState("loading");
    const ready = () => setState("ready");
    const failed = () => setState("failed");
    el.addEventListener("load", ready);
    el.addEventListener("error", failed);
    // three.js comes with the viewer: loaded only when somebody opens the tab
    import("@google/model-viewer").catch(failed);
    return () => {
      el.removeEventListener("load", ready);
      el.removeEventListener("error", failed);
    };
  }, [url]);

  if (sceneQ.isPending) return <p className="text-body-sm text-ink-3">Загрузка…</p>;
  if (sceneQ.isError) {
    return (
      <Notice tone="danger" title="Модель не открылась">
        {sceneQ.error.message}
      </Notice>
    );
  }
  if (!scene || !url) {
    return <p className="text-body-sm text-ink-2">Модели участка ещё нет: она появится после пересборки.</p>;
  }

  const look = (name: string | null) => {
    const el = viewer.current;
    const target = scene.targets.find((t) => t.name === name);
    const aspect = el?.clientHeight ? el.clientWidth / el.clientHeight : 1.6;
    const others = [...scene.targets.filter((t) => t !== target).map((t) => t.box), ...scene.around];
    setPicked(name);
    setCamera(target ? cameraFor(target, others, aspect) : wholePlot(aspect));
  };

  return (
    <div>
      {scene.targets.length > 0 && (
        <div role="group" aria-label="Что показать" className="flex gap-2 overflow-x-auto p-0.5 md:flex-wrap">
          {[null, ...scene.targets.map((t) => t.name)].map((name) => (
            <Button
              key={name ?? ""}
              variant="secondary"
              aria-pressed={picked === name}
              onClick={() => look(name)}
              className="shrink-0 aria-pressed:border-brand aria-pressed:bg-brand-tint aria-pressed:text-brand"
            >
              {name ?? "Весь участок"}
            </Button>
          ))}
        </div>
      )}
      {state === "failed" && (
        <Notice tone="danger" title="Модель не открылась" className="mt-4">
          Обновите страницу. Если не помогло, откройте портал в другом браузере: этому не хватает 3D-графики.
        </Notice>
      )}
      <model-viewer
        ref={viewer}
        src={url}
        alt="Модель дома и участка"
        camera-controls
        interaction-prompt="none"
        shadow-intensity="0.5"
        exposure="0.85"
        field-of-view="38deg"
        min-camera-orbit="auto 0deg 1m"
        max-camera-orbit="auto 89deg 90m"
        camera-target={camera.target}
        camera-orbit={camera.orbit}
        className="mt-4 block h-[calc(100dvh-var(--spacing)*108)] min-h-80 w-full rounded-lg border border-line bg-sunken"
      />
      <p role="status" className="mt-2 text-body-sm text-ink-2">
        {state === "loading" ? "Модель загружается… " : scene.built_at && `Модель от ${formatWhen(scene.built_at)}. `}
        <span className="pointer-coarse:hidden">
          Повернуть — левая кнопка мыши, приблизить — колесо, сдвинуть — правая кнопка.
        </span>
        <span className="hidden pointer-coarse:inline">Повернуть — одним пальцем, приблизить и сдвинуть — двумя.</span>
      </p>
    </div>
  );
}
