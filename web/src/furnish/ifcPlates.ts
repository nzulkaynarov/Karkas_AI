/**
 * Floor slabs and ceilings as the IFC holds them.
 *
 * The EH model writes a slab or a ceiling as several extruded rectangles (the floor build-up
 * layer by layer, a ceiling per room), each with its own profile position. The Pascal IFC
 * converter reads only the first rectangle and drops its position, so it puts one room-sized
 * plate at the origin. This reader returns every rectangle in model coordinates (metres,
 * absolute z) for `applyPlates` in ehScene.ts.
 */
import { IFCCOVERING, IFCEXTRUDEDAREASOLID, IFCRECTANGLEPROFILEDEF, IFCSLAB, IfcAPI } from "web-ifc";

import type { Plate, PlatePart } from "./ehScene";

type Vec3 = [number, number, number];

// web-ifc wraps every attribute value as { type, value }.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Line = any;

const val = (x: Line): Line => (x && typeof x === "object" && "value" in x ? x.value : x);

function coords(point: Line): number[] {
  return ((point?.Coordinates ?? point?.DirectionRatios ?? []) as Line[]).map((c) => Number(val(c)));
}

function isDefault(direction: Line, expected: number[]): boolean {
  if (!direction) return true;
  const d = coords(direction);
  return expected.every((e, i) => Math.abs((d[i] ?? 0) - e) < 1e-9);
}

/** Translation of an axis placement; null when it also rotates (not written by our generator). */
function translation(placement: Line): Vec3 | null {
  if (!placement) return [0, 0, 0];
  if (!isDefault(placement.Axis, [0, 0, 1]) || !isDefault(placement.RefDirection, [1, 0, 0])) return null;
  const [x = 0, y = 0, z = 0] = coords(placement.Location);
  return [x, y, z];
}

/** World offset of a local placement chain, translation only. */
function placementOffset(placement: Line): Vec3 | null {
  let total: Vec3 = [0, 0, 0];
  for (let p = placement; p; p = p.PlacementRelTo) {
    const t = translation(p.RelativePlacement);
    if (!t) return null;
    total = [total[0] + t[0], total[1] + t[1], total[2] + t[2]];
  }
  return total;
}

/** The four corners of a rectangle profile centred at (cx, cy), its X axis along (dx, dy). */
export function rectangleCorners(
  cx: number,
  cy: number,
  xDim: number,
  yDim: number,
  dx = 1,
  dy = 0,
): [number, number][] {
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len;
  const uy = dy / len;
  const hx = xDim / 2;
  const hy = yDim / 2;
  return [
    [-hx, -hy],
    [hx, -hy],
    [hx, hy],
    [-hx, hy],
  ].map(([a, b]) => [cx + a * ux - b * uy, cy + a * uy + b * ux]);
}

function extrudedRectangle(item: Line, base: Vec3): PlatePart | null {
  if (item?.type !== IFCEXTRUDEDAREASOLID) return null;
  if (!isDefault(item.ExtrudedDirection, [0, 0, 1])) return null;
  const at = translation(item.Position);
  const profile = item.SweptArea;
  if (!at || profile?.type !== IFCRECTANGLEPROFILEDEF) return null;
  const [px = 0, py = 0] = coords(profile.Position?.Location);
  const [dx = 1, dy = 0] = profile.Position?.RefDirection ? coords(profile.Position.RefDirection) : [];
  const zMin = base[2] + at[2];
  return {
    polygon: rectangleCorners(
      base[0] + at[0] + px,
      base[1] + at[1] + py,
      Number(val(profile.XDim)),
      Number(val(profile.YDim)),
      dx,
      dy,
    ),
    zMin,
    zMax: zMin + Number(val(item.Depth)),
  };
}

/** Every slab and covering of the model with its rectangles; other shapes are counted as skipped. */
export async function readPlates(bytes: Uint8Array, wasmPath: string): Promise<Plate[]> {
  const api = new IfcAPI();
  api.SetWasmPath(wasmPath, true);
  await api.Init();
  const model = api.OpenModel(bytes);
  try {
    const plates: Plate[] = [];
    for (const type of [IFCSLAB, IFCCOVERING]) {
      const ids = api.GetLineIDsWithType(model, type);
      for (let i = 0; i < ids.size(); i++) {
        const element = api.GetLine(model, ids.get(i), true);
        const base = placementOffset(element.ObjectPlacement);
        const plate: Plate = { name: String(val(element.Name) ?? ""), parts: [], skipped: 0 };
        for (const representation of element.Representation?.Representations ?? []) {
          for (const item of representation.Items ?? []) {
            const part = base && extrudedRectangle(item, base);
            if (part) plate.parts.push(part);
            else plate.skipped += 1;
          }
        }
        plates.push(plate);
      }
    }
    return plates;
  } finally {
    api.CloseModel(model);
  }
}
