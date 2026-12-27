import type { PlotTarget } from "@/types/api";

export interface Camera {
  target: string;
  orbit: string;
}

/** The whole model: the viewer finds its middle; a wide screen lets the camera come closer. */
export const wholePlot = (aspect: number): Camera => ({
  target: "auto auto auto",
  orbit: `25deg 58deg ${aspect > 1.3 ? 78 : 100}%`,
});

const HALF_VIEW = (19 * Math.PI) / 180; // half of the viewer's field of view, 38°
const FROM_SOUTH = 25; // the side of the whole view: kept where no neighbour stands in the way
const TILTS = [60, 48, 36]; // from the vertical: the lower the camera, the more of the walls

type Point = [number, number, number];

/** Whether the way from a point to the camera goes through a box (mm, the plot's frame). */
function crosses(from: Point, to: Point, box: number[]): boolean {
  let near = 0;
  let far = 1;
  for (let i = 0; i < 3; i += 1) {
    const step = to[i] - from[i];
    if (Math.abs(step) < 1e-6) {
      if (from[i] <= box[i] || from[i] >= box[i + 3]) return false;
      continue;
    }
    const a = (box[i] - from[i]) / step;
    const b = (box[i + 3] - from[i]) / step;
    near = Math.max(near, Math.min(a, b));
    far = Math.min(far, Math.max(a, b));
  }
  return near < far;
}

/** How much of a building's place on the plan another box covers, 0 to 1. */
function shared([w, s, , e, n]: number[], o: number[]): number {
  const wide = Math.max(0, Math.min(e, o[3]) - Math.max(w, o[0]));
  const deep = Math.max(0, Math.min(n, o[4]) - Math.max(s, o[1]));
  return (wide * deep) / ((e - w) * (n - s));
}

/** Points spread over the top of a box: what a person wants to see of it. */
function points([w, s, , e, n, top]: number[]): Point[] {
  const at = [0.1, 0.5, 0.9];
  return at.flatMap((u) => at.map((v): Point => [w + (e - w) * u, s + (n - s) * v, top]));
}

/**
 * Where to look at a building from: the side and the height from which its neighbours hide the
 * least of it. The model's axes: x east, y up, z south, metres.
 */
export function cameraFor(target: PlotTarget, neighbours: number[][], aspect: number): Camera {
  const [w, s, low, e, n, top] = target.box;
  const bottom = Math.max(low, 0); // what lies in the ground is not looked at
  const middle: Point = [(w + e) / 2, (s + n) / 2, (bottom + top) / 2];
  const size = Math.hypot(e - w, n - s, top - bottom) / 2;
  const distance = (size / Math.sin(HALF_VIEW)) * Math.max(0.85, 0.85 / aspect);
  // what the building stands on (the plot with its fence) does not hide it
  const others = neighbours.filter((o) => shared(target.box, o) < 0.9);
  let best = { cost: Infinity, turn: 0, tilt: 0 };
  for (const [step, tilt] of TILTS.entries()) {
    for (let turn = -180; turn < 180; turn += 15) {
      const [a, b] = [(turn * Math.PI) / 180, (tilt * Math.PI) / 180];
      const eye: Point = [
        middle[0] + distance * Math.sin(b) * Math.sin(a),
        middle[1] - distance * Math.sin(b) * Math.cos(a),
        middle[2] + distance * Math.cos(b),
      ];
      const hidden = points(target.box).filter((p) => others.some((o) => crosses(p, eye, o))).length;
      const away = Math.abs(((turn - FROM_SOUTH + 540) % 360) - 180) / 180;
      const cost = hidden * 2 + step + away;
      if (cost < best.cost) best = { cost, turn, tilt };
    }
  }
  const m = (mm: number) => `${(mm / 1000).toFixed(2)}m`;
  return {
    target: `${m(middle[0])} ${m(middle[2])} ${m(-middle[1])}`,
    orbit: `${best.turn}deg ${best.tilt}deg ${m(distance)}`,
  };
}
