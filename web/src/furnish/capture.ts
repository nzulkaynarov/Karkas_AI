// One way to take the current frame: the editor's thumbnail generator. It answers through the
// Editor's `onThumbnailCapture` with the rendered picture and the camera it was taken from.
// Photos, saved views and issue pins all use it, one request at a time.
import { emitter } from "@pascal-app/core";

import type { SceneCamera, Vec3 } from "@/types/api";

export interface Shot {
  position: Vec3;
  quaternion?: [number, number, number, number];
  fov?: number;
  target: Vec3 | null;
  type?: "perspective" | "orthographic";
  resolution?: { w: number; h: number };
}

export interface Captured {
  blob: Blob;
  shot: Shot;
}

const PROJECT_ID = "krk-001-eh";
let pending: { resolve: (c: Captured) => void; reject: (e: Error) => void; timer: number } | null = null;

/** Take the frame as shown; `size` is the picture size (a photo is 1920×1080). */
export function captureFrame(size: { w: number; h: number }): Promise<Captured> {
  if (pending) return Promise.reject(new Error("Кадр уже снимается — подождите секунду."));
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => {
      pending = null;
      reject(new Error("Редактор не выдал кадр."));
    }, 20_000);
    pending = { resolve, reject, timer };
    emitter.emit("camera-controls:generate-thumbnail", {
      projectId: PROJECT_ID,
      captureMode: "standard",
      standardSize: size,
    } as never);
  });
}

/** The Editor's `onThumbnailCapture`: hands the frame to whoever asked for it. */
export function onFrameCaptured(blob: Blob, shot: Shot): void {
  const waiting = pending;
  pending = null;
  if (!waiting) return;
  window.clearTimeout(waiting.timer);
  waiting.resolve({ blob, shot });
}

/** Rotate (0, 0, -1) — the camera's look direction — by the quaternion [x, y, z, w]. */
export function lookDirection([x, y, z, w]: [number, number, number, number]): Vec3 {
  // v' = v + 2w(q×v) + 2q×(q×v), with v = (0, 0, -1)
  const v: Vec3 = [0, 0, -1];
  const cx = y * v[2] - z * v[1];
  const cy = z * v[0] - x * v[2];
  const cz = x * v[1] - y * v[0];
  const ccx = y * cz - z * cy;
  const ccy = z * cx - x * cz;
  const ccz = x * cy - y * cx;
  return [v[0] + 2 * (w * cx + ccx), v[1] + 2 * (w * cy + ccy), v[2] + 2 * (w * cz + ccz)];
}

/** The camera of a shot as a pose the editor can return to (`camera-controls:apply-pose`). */
export function cameraOfShot(shot: Shot, lookDistance = 5): SceneCamera {
  let target = shot.target;
  if (!target) {
    const d = lookDirection(shot.quaternion ?? [0, 0, 0, 1]);
    target = [shot.position[0] + d[0] * lookDistance, shot.position[1] + d[1] * lookDistance, shot.position[2] + d[2] * lookDistance];
  }
  return {
    position: shot.position,
    target,
    fov: shot.fov ?? null,
    projection: shot.type ?? "perspective",
  };
}
