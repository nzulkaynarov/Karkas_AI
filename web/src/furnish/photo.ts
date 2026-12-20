/**
 * Camera of a furnish photo. The editor's capture mode reports the shot as three.js holds it:
 * a walk or drone shot carries the camera rotation, an orbit shot may carry only the point
 * it looks at; Blender needs the rotation either way.
 */
import type { PhotoCamera } from "@/types/api";

type Vec3 = [number, number, number];

export interface SnapshotCamera {
  position: Vec3;
  quaternion?: [number, number, number, number];
  fov?: number;
  target: Vec3 | null;
  resolution?: { w: number; h: number };
}

/** Full HD by default: the size of the editor's standard 16:9 capture. */
const DEFAULT_RESOLUTION = { w: 1920, h: 1080 };
const DEFAULT_FOV = 50;

const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a: Vec3, b: Vec3): Vec3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
function unit(v: Vec3): Vec3 {
  const len = Math.hypot(...v);
  return len ? [v[0] / len, v[1] / len, v[2] / len] : v;
}

/**
 * Rotation of a camera at `eye` looking at `target`, world Y up (three.js `lookAt`: the
 * camera looks down its local -Z). Returns [x, y, z, w].
 */
export function lookAtQuaternion(eye: Vec3, target: Vec3): [number, number, number, number] {
  const z = unit(sub(eye, target));
  let x = unit(cross([0, 1, 0], z));
  if (Math.hypot(...x) === 0) x = [1, 0, 0]; // looking straight up or down
  const y = cross(z, x);
  // Columns x, y, z of the rotation matrix to a quaternion.
  const [m00, m10, m20] = x;
  const [m01, m11, m21] = y;
  const [m02, m12, m22] = z;
  const trace = m00 + m11 + m22;
  if (trace > 0) {
    const s = 0.5 / Math.sqrt(trace + 1);
    return [(m21 - m12) * s, (m02 - m20) * s, (m10 - m01) * s, 0.25 / s];
  }
  if (m00 > m11 && m00 > m22) {
    const s = 2 * Math.sqrt(1 + m00 - m11 - m22);
    return [0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s];
  }
  if (m11 > m22) {
    const s = 2 * Math.sqrt(1 + m11 - m00 - m22);
    return [(m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s];
  }
  const s = 2 * Math.sqrt(1 + m22 - m00 - m11);
  return [(m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s];
}

export function photoCamera(shot: SnapshotCamera): PhotoCamera {
  const quaternion =
    shot.quaternion ??
    lookAtQuaternion(shot.position, shot.target ?? [shot.position[0], shot.position[1], shot.position[2] - 1]);
  return {
    position: shot.position,
    quaternion,
    fov: shot.fov ?? DEFAULT_FOV,
    resolution: shot.resolution ?? DEFAULT_RESOLUTION,
  };
}
