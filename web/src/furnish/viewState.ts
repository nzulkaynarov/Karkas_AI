// The view settings a saved view keeps and restores: camera, hidden layers, walls, section
// cut, 2D/3D mode and room fills — all view state of the editor, never the scene.
import { emitter } from "@pascal-app/core";
import { useEditor } from "@pascal-app/editor";
import { useViewer } from "@pascal-app/viewer";

import type { FurnishViewSettings, SceneCamera } from "@/types/api";

import { layerStore } from "./LayerVisibility";

export function currentViewSettings(camera: SceneCamera): FurnishViewSettings {
  const viewer = useViewer.getState();
  return {
    camera,
    hidden_layers: [...layerStore.get()],
    wall_mode: viewer.wallMode as FurnishViewSettings["wall_mode"],
    section: {
      enabled: viewer.sectionEnabled,
      axis: viewer.sectionAxis,
      position: viewer.sectionPosition,
      flipped: viewer.sectionFlipped,
    },
    view_mode: useEditor.getState().viewMode,
    show_zones: viewer.showZones,
  };
}

/** Fly the camera to a pose (the editor animates it). */
export function flyTo(camera: SceneCamera): void {
  emitter.emit("camera-controls:apply-pose", {
    position: camera.position,
    target: camera.target,
    projection: camera.projection ?? "perspective",
    ...(camera.fov ? { fov: camera.fov } : {}),
  });
}

export function applyViewSettings(settings: FurnishViewSettings): void {
  const viewer = useViewer.getState();
  layerStore.set(settings.hidden_layers);
  viewer.setWallMode(settings.wall_mode);
  viewer.setSectionAxis(settings.section.axis);
  viewer.setSectionPosition(settings.section.position);
  viewer.setSectionFlipped(settings.section.flipped);
  viewer.setSectionEnabled(settings.section.enabled);
  viewer.setShowZones(settings.show_zones);
  useEditor.getState().setViewMode(settings.view_mode);
  flyTo(settings.camera);
}
