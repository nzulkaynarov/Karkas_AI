// Layers of the furnish scene: what a viewer may hide to see the rest (the plot, the shell,
// the furniture, each trade). Hiding is a view setting only: it never edits the scene, so
// it works for read-only users and never reaches a saved variant.
import { SITE_CONTEXT_FLAG } from "./siteContext";

export type LayerId = "site" | "walls" | "openings" | "floors" | "furniture" | "sanitary" | "electrical" | "climate";

export const LAYERS: { id: LayerId; label: string }[] = [
  { id: "site", label: "Участок (NH, SB, двор)" },
  { id: "walls", label: "Стены EH" },
  { id: "openings", label: "Окна и двери" },
  { id: "floors", label: "Полы и потолки" },
  { id: "furniture", label: "Мебель" },
  { id: "sanitary", label: "Сантехника" },
  { id: "electrical", label: "Электрика и свет" },
  { id: "climate", label: "Климат и вентиляция" },
];

/**
 * Catalog items by trade, by catalog id (user-made entries carry an 8-character suffix,
 * such as `power-outlet-moa09g0o`). Anything not listed is furniture. Classification only: no
 * rules or limits hang on it.
 */
const ITEM_TRADES: { layer: LayerId; ids: string[] }[] = [
  {
    layer: "electrical",
    ids: [
      "power-outlet",
      "electric-panel",
      "ceiling-lamp",
      "recessed-light",
      "floor-lamp",
      "table-lamp",
      "thermostat",
      "smoke-detector",
      "fire-detector",
      "alarm-keypad",
      "ev-wall-charger",
      "exit-sign",
    ],
  },
  {
    layer: "sanitary",
    ids: [
      "toilet",
      "bathroom-sink",
      "bathtub",
      "shower-angle",
      "shower-square",
      "washing-machine",
      "dishwasher",
      "sprinkler",
      "hydrant",
    ],
  },
  { layer: "climate", ids: ["air-conditioning", "ac-block", "ceiling-fan", "hood", "fireplace"] },
];

/** Node kinds the editor draws itself (when the house is built with Pascal tools). */
const KIND_LAYERS: Record<string, LayerId> = {
  wall: "walls",
  column: "walls",
  door: "openings",
  window: "openings",
  skylight: "openings",
  slab: "floors",
  ceiling: "floors",
  "duct-segment": "climate",
  "duct-fitting": "climate",
  "duct-terminal": "climate",
  "hvac-equipment": "climate",
  lineset: "climate",
  "liquid-line": "climate",
  "pipe-segment": "sanitary",
  "pipe-fitting": "sanitary",
  "pipe-trap": "sanitary",
};

/** Meshes converted from the IFC house model, by their IFC class. */
const IFC_LAYERS: [prefix: string, layer: LayerId][] = [
  ["IFCWALL", "walls"],
  ["IFCCOLUMN", "walls"],
  ["IFCDOOR", "openings"],
  ["IFCWINDOW", "openings"],
  ["IFCSLAB", "floors"],
  ["IFCCOVERING", "floors"],
  ["IFCSANITARYTERMINAL", "sanitary"],
  ["IFCPIPE", "sanitary"],
  ["IFCFLOWTERMINAL", "sanitary"],
  ["IFCLIGHTFIXTURE", "electrical"],
  ["IFCOUTLET", "electrical"],
  ["IFCSWITCHINGDEVICE", "electrical"],
  ["IFCELECTRIC", "electrical"],
  ["IFCDUCT", "climate"],
  ["IFCAIRTERMINAL", "climate"],
  ["IFCSPACEHEATER", "climate"],
  ["IFCBOILER", "climate"],
  ["IFCFURNI", "furniture"],
];

export interface LayerNode {
  type?: string;
  metadata?: Record<string, unknown> | null;
  asset?: { id?: string; category?: string } | null;
}

const USER_SUFFIX = /^-[a-z0-9]{8}$/;

export function itemLayer(assetId: string | undefined): LayerId {
  if (!assetId) return "furniture";
  const matches = (id: string) =>
    assetId === id || (assetId.startsWith(id) && USER_SUFFIX.test(assetId.slice(id.length)));
  return ITEM_TRADES.find((trade) => trade.ids.some(matches))?.layer ?? "furniture";
}

/** The layer a node belongs to, or null for nodes no layer hides (levels, zones, helpers). */
export function layerOf(node: LayerNode): LayerId | null {
  if (node.metadata?.[SITE_CONTEXT_FLAG]) return "site";
  if (node.type === "item") return itemLayer(node.asset?.id);
  if (node.type && KIND_LAYERS[node.type]) return KIND_LAYERS[node.type];
  const ifcType = typeof node.metadata?.ifcType === "string" ? node.metadata.ifcType.toUpperCase() : "";
  if (ifcType) {
    for (const [prefix, layer] of IFC_LAYERS) if (ifcType.startsWith(prefix)) return layer;
  }
  return null;
}

/** Ids of the nodes to hide for the given hidden layers. */
export function hiddenNodeIds(nodes: Record<string, LayerNode>, hidden: ReadonlySet<LayerId>): Set<string> {
  const out = new Set<string>();
  if (hidden.size === 0) return out;
  for (const [id, node] of Object.entries(nodes)) {
    const layer = layerOf(node);
    if (layer && hidden.has(layer)) out.add(id);
  }
  return out;
}

/** How many nodes each layer holds (to show counts and skip empty layers). */
export function layerCounts(nodes: Record<string, LayerNode>): Record<LayerId, number> {
  const counts = Object.fromEntries(LAYERS.map((l) => [l.id, 0])) as Record<LayerId, number>;
  for (const node of Object.values(nodes)) {
    const layer = layerOf(node);
    if (layer) counts[layer] += 1;
  }
  return counts;
}
