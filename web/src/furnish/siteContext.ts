/**
 * The whole plot around the furnished house: the site model (yangibazar.ifc) as meshes.
 *
 * The Pascal converter keeps little of what sits directly on our site (plants, lawns, yard
 * slabs, lights, railings, furniture: only beams), so the context is read with web-ifc the
 * way the converter reads a mesh it cannot type: every product with geometry, transformed
 * to world space. The furnished building (EH) is left out: it comes from dream_home.ifc.
 *
 * Context nodes are a reference to the base geometry, not part of a variant: they carry
 * `SITE_CONTEXT_FLAG` and are stripped before a save and rebuilt on every load.
 */
import {
  IFCBUILDING,
  IFCOPENINGELEMENT,
  IFCRELAGGREGATES,
  IFCRELCONTAINEDINSPATIALSTRUCTURE,
  IFCSPACE,
  IfcAPI,
} from "web-ifc";

import type { SceneGraphLike, SceneNode } from "./ehScene";

export const SITE_CONTEXT_FLAG = "karkasSiteContext";

/** Margin around the plot when the site outline grows to hold the context (the converter's). */
const SITE_MARGIN_M = 5;

interface Primitive {
  positions: number[];
  normals: number[];
  indices: number[];
  color: string;
  opacity: number;
}

export interface SiteMesh {
  expressId: number;
  name: string;
  ifcType: string;
  building: string | null;
  primitives: Primitive[];
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Line = any;

const refId = (x: Line): number => (typeof x === "number" ? x : Number(x?.value));
const r4 = (v: number): number => Math.round(v * 10000) / 10000;
const r3 = (v: number): number => {
  const out = Math.round(v * 1000) / 1000;
  return out === 0 ? 0 : out;
};

function hexColor(c: { x: number; y: number; z: number } | undefined): string {
  if (!c) return "#94a3b8";
  const h = (v: number) =>
    Math.round(Math.max(0, Math.min(1, v)) * 255)
      .toString(16)
      .padStart(2, "0");
  return `#${h(c.x)}${h(c.y)}${h(c.z)}`;
}

/**
 * Every product mesh of the site model, with the building it belongs to. Positions are
 * Pascal world metres: web-ifc already maps IFC Z-up to (x, z, -y).
 */
export async function readSiteMeshes(bytes: Uint8Array, wasmPath: string): Promise<SiteMesh[]> {
  const api = new IfcAPI();
  api.SetWasmPath(wasmPath, true);
  await api.Init();
  const model = api.OpenModel(bytes);
  try {
    // Spatial parent of every element (containment) and every part (aggregation).
    const parent = new Map<number, number>();
    for (const [type, from, to] of [
      [IFCRELAGGREGATES, "RelatingObject", "RelatedObjects"],
      [IFCRELCONTAINEDINSPATIALSTRUCTURE, "RelatingStructure", "RelatedElements"],
    ] as const) {
      const ids = api.GetLineIDsWithType(model, type);
      for (let i = 0; i < ids.size(); i++) {
        const rel = api.GetLine(model, ids.get(i));
        for (const child of rel[to] ?? []) parent.set(refId(child), refId(rel[from]));
      }
    }
    const buildingName = new Map<number, string | null>();
    const buildingOf = (id: number): string | null => {
      if (buildingName.has(id)) return buildingName.get(id) ?? null;
      let name: string | null = null;
      for (let p: number | undefined = id, guard = 0; p !== undefined && guard < 64; p = parent.get(p), guard++) {
        if (api.GetLineType(model, p) === IFCBUILDING) {
          name = String(api.GetLine(model, p).Name?.value ?? "");
          break;
        }
      }
      buildingName.set(id, name);
      return name;
    };

    const meshes: SiteMesh[] = [];
    api.StreamAllMeshes(model, (flat) => {
      const id = flat.expressID;
      const type = api.GetLineType(model, id);
      if (type === IFCSPACE || type === IFCOPENINGELEMENT) return;
      const primitives: Primitive[] = [];
      for (let g = 0; g < flat.geometries.size(); g++) {
        const placed = flat.geometries.get(g);
        const m = placed.flatTransformation;
        const geometry = api.GetGeometry(model, placed.geometryExpressID);
        const v = api.GetVertexArray(geometry.GetVertexData(), geometry.GetVertexDataSize());
        const indices = Array.from(api.GetIndexArray(geometry.GetIndexData(), geometry.GetIndexDataSize()));
        geometry.delete?.();
        const positions: number[] = [];
        const normals: number[] = [];
        for (let k = 0; k + 5 < v.length; k += 6) {
          const [x, y, z, nx, ny, nz] = [v[k], v[k + 1], v[k + 2], v[k + 3], v[k + 4], v[k + 5]];
          positions.push(
            r4(m[0] * x + m[4] * y + m[8] * z + m[12]),
            r4(m[1] * x + m[5] * y + m[9] * z + m[13]),
            r4(m[2] * x + m[6] * y + m[10] * z + m[14]),
          );
          const wx = m[0] * nx + m[4] * ny + m[8] * nz;
          const wy = m[1] * nx + m[5] * ny + m[9] * nz;
          const wz = m[2] * nx + m[6] * ny + m[10] * nz;
          const len = Math.hypot(wx, wy, wz) || 1;
          normals.push(r3(wx / len), r3(wy / len), r3(wz / len));
        }
        if (indices.length >= 3 && positions.length >= 9) {
          primitives.push({
            positions,
            normals,
            indices,
            color: hexColor(placed.color),
            opacity: Math.max(0, Math.min(1, placed.color?.w ?? 1)),
          });
        }
      }
      if (!primitives.length) return;
      meshes.push({
        expressId: id,
        name: String(api.GetLine(model, id).Name?.value ?? ""),
        ifcType: api.GetNameFromTypeCode(type),
        building: buildingOf(id),
        primitives,
      });
    });
    return meshes;
  } finally {
    api.CloseModel(model);
  }
}

export interface SiteContextReport {
  meshes: number;
  /** Buildings shown as context (the furnished one excluded). */
  buildings: string[];
}

/**
 * Put the site around the furnished house: context meshes under the site node, the site
 * outline grown to hold them, and each level raised to its IFC storey elevation so the
 * house stands on the plot at its true height (the converter stacks levels from zero).
 */
export function addSiteContext(scene: SceneGraphLike, meshes: SiteMesh[], skipBuildings: string[]): SiteContextReport {
  const site = Object.values(scene.nodes).find((n) => n.type === "site");
  if (!site) return { meshes: 0, buildings: [] };
  const buildings = new Set<string>();
  let minX = Infinity;
  let maxX = -Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;
  let added = 0;
  for (const mesh of meshes) {
    if (mesh.building && skipBuildings.includes(mesh.building)) continue;
    const id = `imesh_site_${mesh.expressId}`;
    if (scene.nodes[id]) continue;
    if (mesh.building) buildings.add(mesh.building);
    for (const p of mesh.primitives) {
      for (let i = 0; i + 2 < p.positions.length; i += 3) {
        minX = Math.min(minX, p.positions[i]);
        maxX = Math.max(maxX, p.positions[i]);
        minZ = Math.min(minZ, p.positions[i + 2]);
        maxZ = Math.max(maxZ, p.positions[i + 2]);
      }
    }
    scene.nodes[id] = {
      object: "node",
      id,
      type: "imported-mesh",
      name: mesh.name || mesh.ifcType,
      parentId: site.id,
      visible: true,
      position: [0, 0, 0],
      rotation: [0, 0, 0],
      primitives: mesh.primitives,
      metadata: { [SITE_CONTEXT_FLAG]: true, ifcType: mesh.ifcType, expressID: mesh.expressId, source: "yangibazar.ifc" },
    };
    site.children = [...(site.children ?? []), id];
    added += 1;
  }
  if (added) growSiteOutline(site, minX, maxX, minZ, maxZ);
  for (const level of Object.values(scene.nodes)) {
    const elevation = level.metadata?.elevation;
    if (level.type === "level" && typeof elevation === "number") level.baseElevation = elevation;
  }
  return { meshes: added, buildings: [...buildings].sort() };
}

function growSiteOutline(site: SceneNode, minX: number, maxX: number, minZ: number, maxZ: number): void {
  const outline = site.polygon as { type?: string; points?: [number, number][] } | undefined;
  const points = outline?.points ?? [];
  const xs = [minX - SITE_MARGIN_M, maxX + SITE_MARGIN_M, ...points.map((p) => p[0])];
  const zs = [minZ - SITE_MARGIN_M, maxZ + SITE_MARGIN_M, ...points.map((p) => p[1])];
  const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)].map(r4);
  site.polygon = {
    ...(outline ?? {}),
    type: "polygon",
    points: [
      [x0, z0],
      [x1, z0],
      [x1, z1],
      [x0, z1],
    ],
  };
}

/** The scene without the site context: what a variant stores. */
export function stripSiteContext<T extends SceneGraphLike>(scene: T): T {
  const nodes: Record<string, SceneNode> = {};
  for (const [id, node] of Object.entries(scene.nodes)) {
    if (node.metadata?.[SITE_CONTEXT_FLAG]) continue;
    nodes[id] = node;
  }
  for (const node of Object.values(nodes)) {
    if (node.children) {
      const kept = node.children.filter((c) => typeof c !== "string" || c in nodes);
      if (kept.length !== node.children.length) nodes[node.id] = { ...node, children: kept };
    }
  }
  return { ...scene, nodes, rootNodeIds: scene.rootNodeIds.filter((id) => id in nodes) };
}
