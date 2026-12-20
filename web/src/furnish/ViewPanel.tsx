// «Вид»: what the scene shows. Layers (by trade), walls, a section cut and the 2D plan, all
// view settings of the editor and viewer stores: nothing here edits the scene or the variant.
import { useScene } from "@pascal-app/core";
import { useEditor } from "@pascal-app/editor";
import { useViewer } from "@pascal-app/viewer";
import { useMemo } from "react";

import { LAYERS, layerCounts, type LayerNode } from "./layers";
import { layerStore, useHiddenLayers } from "./LayerVisibility";

type WallMode = "up" | "cutaway" | "down" | "translucent";
type ViewMode = "3d" | "2d" | "split";
type Axis = "x" | "y" | "z";

const WALL_MODES: [WallMode, string][] = [
  ["up", "целиком"],
  ["cutaway", "срез у камеры"],
  ["down", "низкие"],
  ["translucent", "прозрачные"],
];
const VIEW_MODES: [ViewMode, string][] = [
  ["3d", "3D"],
  ["2d", "План"],
  ["split", "План + 3D"],
];
const AXES: [Axis, string, [number, number]][] = [
  // (metres in the scene frame: y up; x and z across the plot)
  ["y", "по высоте", [0, 8]],
  ["x", "поперёк X", [-40, 40]],
  ["z", "поперёк Z", [-40, 40]],
];

const chip =
  "rounded-md border border-border px-2 py-1 hover:bg-accent focus-visible:outline-none focus-visible:ring-2 aria-pressed:bg-foreground aria-pressed:text-background";

export function ViewPanel() {
  const hidden = useHiddenLayers();
  const nodes = useScene((s) => s.nodes) as unknown as Record<string, LayerNode>;
  const counts = useMemo(() => layerCounts(nodes), [nodes]);
  const wallMode = useViewer((s) => s.wallMode) as WallMode;
  const showZones = useViewer((s) => s.showZones);
  const sectionEnabled = useViewer((s) => s.sectionEnabled);
  const sectionAxis = useViewer((s) => s.sectionAxis) as Axis;
  const sectionPosition = useViewer((s) => s.sectionPosition);
  const viewMode = useEditor((s) => s.viewMode) as ViewMode;
  const range = AXES.find(([a]) => a === sectionAxis)?.[2] ?? [-40, 40];

  return (
    <div className="space-y-4 p-3 text-xs">
      <section aria-labelledby="layers-title" className="space-y-1.5">
        <h3 id="layers-title" className="font-semibold text-sm">
          Слои
        </h3>
        <p className="text-muted-foreground">Скрытие — только на экране: вариант и модель не меняются.</p>
        <ul className="space-y-1">
          {LAYERS.filter((l) => counts[l.id] > 0).map((l) => (
            <li key={l.id}>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={!hidden.has(l.id)} onChange={() => layerStore.toggle(l.id)} />
                <span className="flex-1">{l.label}</span>
                <span className="text-muted-foreground">{counts[l.id]}</span>
              </label>
            </li>
          ))}
        </ul>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={showZones}
            onChange={(e) => useViewer.getState().setShowZones(e.target.checked)}
          />
          Помещения (заливка и подписи)
        </label>
      </section>

      <section aria-labelledby="walls-title" className="space-y-1.5">
        <h3 id="walls-title" className="font-semibold text-sm">
          Стены
        </h3>
        <div className="flex flex-wrap gap-1.5">
          {WALL_MODES.map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              aria-pressed={wallMode === mode}
              onClick={() => useViewer.getState().setWallMode(mode)}
              className={chip}
            >
              {label}
            </button>
          ))}
        </div>
      </section>

      <section aria-labelledby="section-title" className="space-y-1.5">
        <h3 id="section-title" className="font-semibold text-sm">
          Сечение
        </h3>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={sectionEnabled}
            onChange={(e) => {
              const viewer = useViewer.getState();
              // a first cut at 1.5 m above the floor reads as a plan
              if (e.target.checked && viewer.sectionAxis === "y" && viewer.sectionPosition === 0) {
                viewer.setSectionPosition(2);
              }
              viewer.setSectionEnabled(e.target.checked);
            }}
          />
          Разрезать модель
        </label>
        {sectionEnabled && (
          <>
            <div className="flex flex-wrap gap-1.5">
              {AXES.map(([axis, label]) => (
                <button
                  key={axis}
                  type="button"
                  aria-pressed={sectionAxis === axis}
                  onClick={() => useViewer.getState().setSectionAxis(axis)}
                  className={chip}
                >
                  {label}
                </button>
              ))}
              <button type="button" onClick={() => useViewer.getState().setSectionFlipped(!useViewer.getState().sectionFlipped)} className={chip}>
                другая сторона
              </button>
            </div>
            <label className="flex items-center gap-2">
              <span className="sr-only">Положение сечения, м</span>
              <input
                type="range"
                min={range[0]}
                max={range[1]}
                step={0.05}
                value={sectionPosition}
                onChange={(e) => useViewer.getState().setSectionPosition(Number(e.target.value))}
                className="flex-1"
              />
              <span className="w-12 text-right tabular-nums">{sectionPosition.toFixed(2)} м</span>
            </label>
          </>
        )}
      </section>

      <section aria-labelledby="mode-title" className="space-y-1.5">
        <h3 id="mode-title" className="font-semibold text-sm">
          Режим
        </h3>
        <div className="flex flex-wrap gap-1.5">
          {VIEW_MODES.map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              aria-pressed={viewMode === mode}
              onClick={() => useEditor.getState().setViewMode(mode)}
              className={chip}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="text-muted-foreground">
          Замер — «линейка» в нижнем меню (M): расстояние, угол, площадь. Свет и время суток — значок солнца.
        </p>
      </section>
    </div>
  );
}
