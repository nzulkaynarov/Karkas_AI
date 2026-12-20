/**
 * A furnishing variant holds only what people placed — catalog items and the editor's own
 * engineering runs (pipes, ducts, traps, fittings, HVAC units, refrigerant lines) — never a
 * copy of the house: the house always comes from the current model, built on the server.
 * Every reference from a placed node to the house (level, wall, ceiling, host) is kept by
 * IFC name, so it lands on the same wall after the model is rebuilt, whatever new ids.
 */
import type { SceneGraphLike, SceneNode } from "./ehScene";

export const OVERLAY_FORMAT = "karkas-furnish-overlay/1";

/** What an item hangs on, by IFC name: stable across rebuilds of the house scene. */
export interface Anchor {
  type: string;
  name: string;
}

/** Stored as a Pascal-shaped scene (nodes + rootNodeIds) so the variant store checks it as one. */
export interface FurnishOverlay {
  format: typeof OVERLAY_FORMAT;
  nodes: Record<string, SceneNode>;
  rootNodeIds: string[];
  anchors: Record<string, Anchor>;
}

/** Node kinds people place on top of the house (the editor's engineering tools included). */
export const PLACED_KINDS = new Set([
  "item",
  "pipe-segment",
  "pipe-fitting",
  "pipe-trap",
  "duct-segment",
  "duct-fitting",
  "duct-terminal",
  "hvac-equipment",
  "lineset",
  "liquid-line",
]);

/** Every string anywhere in a placed node (nested too: `wallAttachment.wallId` of a pipe). */
function strings(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) for (const v of value) strings(v, out);
  else if (value && typeof value === "object") for (const v of Object.values(value)) strings(v, out);
  return out;
}

/** A copy of `value` with every string mapped; `undefined` from `fn` drops that field. */
function mapStrings(value: unknown, fn: (s: string) => string | undefined): unknown {
  if (typeof value === "string") return fn(value);
  if (Array.isArray(value)) return value.map((v) => mapStrings(v, fn));
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) {
      const mapped = mapStrings(v, fn);
      if (mapped !== undefined) out[k] = mapped;
    }
    return out;
  }
  return value;
}

export function isOverlay(value: unknown): value is FurnishOverlay {
  return typeof value === "object" && value !== null && (value as { format?: unknown }).format === OVERLAY_FORMAT;
}

/** The items of a scene with the names of what they hang on. */
export function extractOverlay(scene: SceneGraphLike): FurnishOverlay {
  const nodes: Record<string, SceneNode> = {};
  const anchors: Record<string, Anchor> = {};
  for (const node of Object.values(scene.nodes)) {
    if (PLACED_KINDS.has(node.type)) nodes[node.id] = structuredClone(node);
  }
  const isHouse = (id: string) => !nodes[id] && Boolean(scene.nodes[id]?.name);
  for (const item of Object.values(nodes)) {
    const { id: _id, ...fields } = item;
    for (const ref of strings(fields)) {
      if (!isHouse(ref)) continue;
      const target = scene.nodes[ref];
      anchors[target.id] = { type: target.type, name: target.name as string };
    }
  }
  return { format: OVERLAY_FORMAT, nodes, rootNodeIds: [], anchors };
}

export interface OverlayReport {
  placed: number;
  /**
   * Items whose wall, ceiling or level is gone from the model. They are not put anywhere (a
   * socket of a removed wall has no place), but they stay in the variant: `mergeUnplaced`
   * carries them into the next save, so nothing a person placed is lost silently.
   */
  unplaced: FurnishOverlay;
  unplacedNames: string[];
}

function displayName(item: SceneNode): string {
  const asset = item.asset as { name?: string } | undefined;
  return asset?.name ?? item.name ?? item.id;
}

/** Put the items on the current house: every reference is found again by IFC name. */
export function applyOverlay(scene: SceneGraphLike, overlay: FurnishOverlay): OverlayReport {
  const byName = new Map<string, string>();
  for (const node of Object.values(scene.nodes)) {
    if (node.name) byName.set(`${node.type}:${node.name}`, node.id);
  }
  const resolve = (id: unknown): string | undefined => {
    if (typeof id !== "string") return undefined;
    const anchor = overlay.anchors[id];
    return anchor ? byName.get(`${anchor.type}:${anchor.name}`) : undefined;
  };

  // An item is placed when its host is in the house, or is an item that is placed.
  const placed = new Map<string, string>(); // item id -> host id in the scene
  const hostOf = (id: string, seen = new Set<string>()): string | undefined => {
    if (placed.has(id)) return placed.get(id);
    const item = overlay.nodes[id];
    const parent = typeof item?.parentId === "string" ? item.parentId : undefined;
    if (!parent || seen.has(id)) return undefined;
    seen.add(id);
    const host = overlay.nodes[parent] ? (hostOf(parent, seen) ? parent : undefined) : resolve(parent);
    if (host) placed.set(id, host);
    return host;
  };

  const unplaced: FurnishOverlay = { format: OVERLAY_FORMAT, nodes: {}, rootNodeIds: [], anchors: {} };
  const unplacedNames: string[] = [];
  let count = 0;
  for (const original of Object.values(overlay.nodes)) {
    const host = hostOf(original.id);
    if (!host) {
      unplaced.nodes[original.id] = original;
      for (const value of strings(original)) {
        if (overlay.anchors[value]) unplaced.anchors[value] = overlay.anchors[value];
      }
      unplacedNames.push(displayName(original));
      continue;
    }
    // every other link to the house (wall, host…, nested too) follows its IFC name; a link
    // to something gone from the model is dropped
    const { parentId: _parent, ...rest } = original;
    const item = {
      ...(mapStrings(rest, (value) => (overlay.anchors[value] ? resolve(value) : value)) as SceneNode),
      parentId: host,
    };
    scene.nodes[item.id] = item;
    const parent = scene.nodes[host];
    if (parent && !overlay.nodes[host]) {
      const children = Array.isArray(parent.children) ? (parent.children as string[]) : [];
      if (!children.includes(item.id)) parent.children = [...children, item.id];
    }
    count += 1;
  }
  return { placed: count, unplaced, unplacedNames };
}

/** The items to save: those in the scene now, plus those the current model had no place for. */
export function mergeUnplaced(current: FurnishOverlay, unplaced: FurnishOverlay | null): FurnishOverlay {
  if (!unplaced) return current;
  return {
    ...current,
    nodes: { ...unplaced.nodes, ...current.nodes },
    anchors: { ...unplaced.anchors, ...current.anchors },
  };
}
