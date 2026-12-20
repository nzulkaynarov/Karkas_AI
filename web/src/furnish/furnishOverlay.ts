/**
 * A furnishing variant holds only what people placed (catalog items), never a copy of the house:
 * the house always comes from the current model, built on the server. Each item keeps the
 * IFC names of what it hangs on (level, wall, ceiling), so it lands on the same wall after the
 * model is rebuilt, whatever ids the new scene gives that wall.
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

const REFS = ["parentId", "wallId"] as const;

export function isOverlay(value: unknown): value is FurnishOverlay {
  return typeof value === "object" && value !== null && (value as { format?: unknown }).format === OVERLAY_FORMAT;
}

/** The items of a scene with the names of what they hang on. */
export function extractOverlay(scene: SceneGraphLike): FurnishOverlay {
  const nodes: Record<string, SceneNode> = {};
  const anchors: Record<string, Anchor> = {};
  for (const node of Object.values(scene.nodes)) {
    if (node.type === "item") nodes[node.id] = structuredClone(node);
  }
  for (const item of Object.values(nodes)) {
    for (const ref of REFS) {
      const id = item[ref];
      if (typeof id !== "string" || nodes[id] || anchors[id]) continue;
      const target = scene.nodes[id];
      if (target?.name) anchors[id] = { type: target.type, name: target.name };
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
      for (const ref of REFS) {
        const id = original[ref];
        if (typeof id === "string" && overlay.anchors[id]) unplaced.anchors[id] = overlay.anchors[id];
      }
      unplacedNames.push(displayName(original));
      continue;
    }
    const item = structuredClone(original);
    item.parentId = host;
    if (typeof item.wallId === "string" && !overlay.nodes[item.wallId]) {
      const wall = resolve(item.wallId);
      if (wall) item.wallId = wall;
      else delete item.wallId;
    }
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
