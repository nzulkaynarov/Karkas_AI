/**
 * Adapts the Pascal scene converted from dream_home.ifc to the house as the model holds it.
 *
 * `@pascal-app/ifc-converter` reads three things differently from our IFC:
 * - wall thickness: it takes the first material layer (20 mm plaster), or the wall length
 *   for walls along Y; the true thickness is the sum of the layers;
 * - openings: our elements keep an identity placement (project IFC standard), so the
 *   converter cannot find where along the wall a window or door sits; the plan section
 *   (`/api/geometry/eh-section`) and the opening table give the true place and sill;
 * - a wall whose body it cannot read as an extrusion (Partition_05) comes in as a mesh;
 * - slabs and ceilings: it keeps only the first rectangle of each, centred on the origin
 *   (`applyPlates` puts every rectangle back from the IFC, read by ifcPlates.ts);
 * - openings with no window or door (an arch between rooms) it drops, so the wall comes in
 *   solid; `addPassages` puts them back as the editor's own passage (a door node with
 *   `openingKind: "opening"`: a cut in the wall, no leaf, no frame).
 *
 * Coordinates: Pascal plan point [x, z] = model point (x, -y) in metres.
 */

import type { EhOpeningItem, EhSectionOpening, EhSectionPassage } from "@/types/api";

export interface SceneNode {
  id: string;
  type: string;
  name?: string;
  parentId?: string | null;
  children?: string[];
  metadata?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface SceneGraphLike {
  nodes: Record<string, SceneNode>;
  rootNodeIds: string[];
  [key: string]: unknown;
}

export interface EhPlanData {
  openings: EhSectionOpening[];
  passages?: EhSectionPassage[];
  opening_records: EhOpeningItem[];
}

export interface AdaptReport {
  wallsThickness: number;
  openingsPlaced: number;
  openingsUnmatched: string[];
  meshesToWalls: string[];
}

type Vec2 = [number, number];

interface MaterialLayer {
  thickness?: number;
}

function layersThickness(node: SceneNode): number | null {
  const layers = node.metadata?.materialLayers as MaterialLayer[] | undefined;
  if (!Array.isArray(layers) || layers.length === 0) return null;
  const total = layers.reduce((sum, l) => sum + (typeof l.thickness === "number" ? l.thickness : 0), 0);
  return total > 0 ? total : null;
}

/** Wall-local position of a plan point: distance along the wall from its start. */
export function alongWall(start: Vec2, end: Vec2, point: Vec2): number {
  const dx = end[0] - start[0];
  const dz = end[1] - start[1];
  const len = Math.hypot(dx, dz);
  if (len === 0) return 0;
  return ((point[0] - start[0]) * dx + (point[1] - start[1]) * dz) / len;
}

function round(v: number): number {
  return Math.round(v * 10000) / 10000;
}

interface MeshPrimitive {
  positions?: number[];
}

/** A straight wall from a mesh: long horizontal side of the box is the axis, short side the thickness. */
function wallFromMesh(mesh: SceneNode): Pick<SceneNode, "start" | "end" | "thickness" | "height"> | null {
  const prims = (mesh.primitives as MeshPrimitive[] | undefined) ?? [];
  const xs: number[] = [];
  const ys: number[] = [];
  const zs: number[] = [];
  for (const p of prims) {
    const pos = p.positions ?? [];
    for (let i = 0; i + 2 < pos.length; i += 3) {
      xs.push(pos[i]);
      ys.push(pos[i + 1]);
      zs.push(pos[i + 2]);
    }
  }
  if (xs.length === 0) return null;
  const [x0, x1, y0, y1, z0, z1] = [
    Math.min(...xs),
    Math.max(...xs),
    Math.min(...ys),
    Math.max(...ys),
    Math.min(...zs),
    Math.max(...zs),
  ];
  const alongX = x1 - x0 >= z1 - z0;
  const mid = alongX ? (z0 + z1) / 2 : (x0 + x1) / 2;
  const start: Vec2 = alongX ? [x0, mid] : [mid, z1];
  const end: Vec2 = alongX ? [x1, mid] : [mid, z0];
  const boxThickness = alongX ? z1 - z0 : x1 - x0;
  return {
    start: start.map(round),
    end: end.map(round),
    thickness: round(layersThickness(mesh) ?? boxThickness),
    height: round(y1 - y0),
  };
}

function removeSubtrees(scene: SceneGraphLike, roots: string[]): void {
  const nodes = scene.nodes;
  const gone = new Set<string>();
  const stack = [...roots];
  while (stack.length) {
    const id = stack.pop() as string;
    if (gone.has(id)) continue;
    gone.add(id);
    for (const child of nodes[id]?.children ?? []) stack.push(child);
    for (const n of Object.values(nodes)) if (n.parentId === id) stack.push(n.id);
  }
  for (const id of gone) delete nodes[id];
  for (const n of Object.values(nodes)) if (n.children) n.children = n.children.filter((c) => !gone.has(c));
  scene.rootNodeIds = scene.rootNodeIds.filter((id) => !gone.has(id));
}

/**
 * Keep only the named levels (furnishing happens on EH_E1; footings and roof parapets only
 * get in the way). Removes the other levels with everything under them.
 */
export function keepLevels(scene: SceneGraphLike, names: string[]): string[] {
  const dropped = Object.values(scene.nodes).filter((n) => n.type === "level" && !names.includes(n.name ?? ""));
  removeSubtrees(
    scene,
    dropped.map((n) => n.id),
  );
  return dropped.map((n) => n.name ?? n.id);
}

/** One extruded rectangle of a slab or a ceiling: model plan polygon (m), absolute z range. */
export interface PlatePart {
  polygon: Vec2[];
  zMin: number;
  zMax: number;
}

/** A slab or covering of the IFC with its rectangles (see ifcPlates.ts). */
export interface Plate {
  name: string;
  parts: PlatePart[];
  /** Representation items that are not plain rectangles: not placed. */
  skipped: number;
}

export interface PlatesReport {
  placed: number;
  /** Converter nodes removed because the model gave no rectangle for them. */
  dropped: string[];
  /** Slabs at the level top or above: the floor of the level above (the attic), not shown. */
  aboveLevel: string[];
}

/**
 * Put slabs and ceilings where the model has them. The converter keeps one rectangle per
 * element, centred on the origin; the model writes a floor as layers of the same rectangles
 * and a ceiling as one rectangle per room. Each footprint becomes its own node: a slab with
 * its top at the highest layer (thickness down to the lowest), a ceiling at the underside.
 * Heights are relative to the level (IFC storey elevation in `metadata.elevation`).
 */
export function applyPlates(scene: SceneGraphLike, plates: Plate[]): PlatesReport {
  // (a node left with no footprint, such as the attic floor slab, is removed too)
  const report: PlatesReport = { placed: 0, dropped: [], aboveLevel: [] };
  const byName = new Map(plates.map((p) => [p.name, p]));
  const targets = Object.values(scene.nodes).filter((n) => n.type === "slab" || n.type === "ceiling");
  const drop: string[] = [];
  for (const node of targets) {
    const plate = byName.get(node.name ?? "");
    const level = node.parentId ? scene.nodes[node.parentId] : undefined;
    const levelZ = Number(level?.metadata?.elevation ?? 0);
    const levelHeight = typeof level?.height === "number" ? level.height : Infinity;
    if (!plate?.parts.length || !level) {
      drop.push(node.id);
      report.dropped.push(node.name ?? node.id);
      continue;
    }
    const footprints = new Map<string, PlatePart>();
    for (const part of plate.parts) {
      const key = part.polygon.map(([x, y]) => `${round(x)},${round(y)}`).join(";");
      const seen = footprints.get(key);
      footprints.set(
        key,
        seen
          ? { ...seen, zMin: Math.min(seen.zMin, part.zMin), zMax: Math.max(seen.zMax, part.zMax) }
          : part,
      );
    }
    const ids: string[] = [];
    const parts = [...footprints.values()].filter(
      (part) => node.type !== "slab" || part.zMax - levelZ < levelHeight - 1e-6,
    );
    if (parts.length < footprints.size) report.aboveLevel.push(node.name ?? node.id);
    parts.forEach((part, i) => {
      const id = `${node.id}_${i + 1}`;
      const polygon = part.polygon.map(([x, y]) => [round(x), round(-y)]);
      scene.nodes[id] =
        node.type === "slab"
          ? {
              ...node,
              id,
              polygon,
              holes: [],
              elevation: round(part.zMax - levelZ),
              thickness: round(part.zMax - part.zMin),
            }
          : { ...node, id, polygon, holes: [], children: [], height: round(part.zMin - levelZ) };
      ids.push(id);
    });
    level.children = (level.children ?? []).flatMap((c) => (c === node.id ? ids : [c]));
    delete scene.nodes[node.id];
    report.placed += ids.length;
  }
  removeSubtrees(scene, drop);
  return report;
}

/**
 * Walkthrough start inside the house: without a spawn point the editor starts the walk at
 * the site origin, metres away from the EH house. Placed at the centre of the named room.
 */
export function addSpawn(scene: SceneGraphLike, roomName: string): string | null {
  const zone = Object.values(scene.nodes).find((n) => n.type === "zone" && n.name === roomName);
  const polygon = zone?.polygon as Vec2[] | undefined;
  if (!zone?.parentId || !polygon?.length) return null;
  if (Object.values(scene.nodes).some((n) => n.type === "spawn")) return null;
  const cx = polygon.reduce((sum, p) => sum + p[0], 0) / polygon.length;
  const cz = polygon.reduce((sum, p) => sum + p[1], 0) / polygon.length;
  const id = "spawn_eh_entry";
  scene.nodes[id] = {
    object: "node",
    id,
    type: "spawn",
    name: `Старт прогулки: ${roomName}`,
    parentId: zone.parentId,
    visible: true,
    position: [round(cx), 0, round(cz)],
    rotation: 0,
  };
  const level = scene.nodes[zone.parentId];
  if (level?.children) level.children.push(id);
  return id;
}

export function adaptEhScene(scene: SceneGraphLike, plan: EhPlanData): AdaptReport {
  const report: AdaptReport = { wallsThickness: 0, openingsPlaced: 0, openingsUnmatched: [], meshesToWalls: [] };
  const nodes = scene.nodes;

  for (const node of Object.values(nodes)) {
    if (node.type !== "wall") continue;
    const t = layersThickness(node);
    if (t != null && Math.abs((node.thickness as number) - t) > 1e-6) {
      node.thickness = round(t);
      report.wallsThickness += 1;
    }
  }

  for (const mesh of Object.values(nodes)) {
    if (mesh.type !== "imported-mesh" || mesh.metadata?.ifcType !== "IFCWALL") continue;
    const geometry = wallFromMesh(mesh);
    if (!geometry) continue;
    const id = `wall_eh_${(mesh.name ?? mesh.id).toLowerCase().replace(/[^a-z0-9]+/g, "_")}`;
    const { primitives: _p, position: _pos, rotation: _r, ...rest } = mesh;
    nodes[id] = {
      ...rest,
      ...geometry,
      id,
      type: "wall",
      children: [],
      frontSide: "unknown",
      backSide: "unknown",
    };
    delete nodes[mesh.id];
    const parent = mesh.parentId ? nodes[mesh.parentId] : undefined;
    if (parent?.children) parent.children = parent.children.map((c) => (c === mesh.id ? id : c));
    report.meshesToWalls.push(mesh.name ?? mesh.id);
  }

  const bboxByName = new Map(plan.openings.map((o) => [o.name, o.bbox]));
  const recordByName = new Map(
    plan.opening_records.filter((r) => r.element_name).map((r) => [r.element_name as string, r]),
  );
  for (const node of Object.values(nodes)) {
    if (node.type !== "window" && node.type !== "door") continue;
    const wall = typeof node.wallId === "string" ? nodes[node.wallId] : undefined;
    const bbox = node.name ? bboxByName.get(node.name) : undefined;
    if (!wall || !bbox) {
      report.openingsUnmatched.push(node.name ?? node.id);
      continue;
    }
    const centre: Vec2 = [(bbox[0] + bbox[2]) / 2000, -(bbox[1] + bbox[3]) / 2000];
    const u = alongWall(wall.start as Vec2, wall.end as Vec2, centre);
    const height = node.height as number;
    const record = node.name ? recordByName.get(node.name) : undefined;
    const sill = node.type === "window" && record ? record.sill_mm / 1000 : 0;
    const position = (node.position as number[] | undefined) ?? [0, 0, 0];
    node.position = [round(u), round(sill + height / 2), position[2] ?? 0];
    report.openingsPlaced += 1;
  }
  return report;
}

/**
 * Open passages of the plan (openings with no window or door) as the editor's passage: a
 * door node with `openingKind: "opening"` on its wall, placed by the plan section and sized by
 * the opening table. Idempotent (a passage already there is kept), so saved variants made
 * before passages came in get them on load. Returns the names of the passages added.
 */
export function addPassages(scene: SceneGraphLike, plan: EhPlanData): string[] {
  const nodes = scene.nodes;
  const template = Object.values(nodes).find((n) => n.type === "door");
  const present = new Set(Object.values(nodes).map((n) => n.name));
  const records = new Map(plan.opening_records.map((r) => [r.record_id, r]));
  const added: string[] = [];
  for (const passage of plan.passages ?? []) {
    if (!template || present.has(passage.name) || !passage.wall) continue;
    const wall = Object.values(nodes).find((n) => n.type === "wall" && n.name === passage.wall);
    const record = records.get(passage.name);
    if (!wall || !record) continue;
    const [x0, y0, x1, y1] = passage.bbox;
    const centre: Vec2 = [(x0 + x1) / 2000, -(y0 + y1) / 2000];
    const width = record.width_mm / 1000;
    const height = record.height_mm / 1000;
    const id = `door_eh_${passage.name.toLowerCase().replace(/[^a-z0-9]+/g, "_")}`;
    nodes[id] = {
      ...template,
      id,
      name: passage.name,
      parentId: wall.id,
      wallId: wall.id,
      children: [],
      metadata: { ifcType: "IFCOPENINGELEMENT", mark: record.mark, passage: true },
      position: [round(alongWall(wall.start as Vec2, wall.end as Vec2, centre)), round(record.sill_mm / 1000 + height / 2), 0],
      rotation: [0, 0, 0],
      width: round(width),
      height: round(height),
      openingKind: "opening",
      openingShape: "rectangle",
      threshold: false,
      handle: false,
      doorCloser: false,
      panicBar: false,
    };
    wall.children = [...(wall.children ?? []), id];
    added.push(passage.name);
  }
  return added;
}
