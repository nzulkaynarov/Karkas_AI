// Plain Russian names for what a person clicked in the 3D scene: «Кухня · стена»,
// «Санузел · унитаз». The room comes from the editor's zones (IfcSpace names).
import { ITEM_NAMES_RU } from "./itemNamesRu";
import { SITE_CONTEXT_FLAG } from "./siteContext";

const KIND_NAMES: Record<string, string> = {
  wall: "стена",
  door: "дверь",
  window: "окно",
  slab: "пол",
  ceiling: "потолок",
  roof: "кровля",
  column: "колонна",
  stair: "лестница",
  fence: "ограждение",
  zone: "помещение",
  site: "участок",
};

const IFC_NAMES: [prefix: string, name: string][] = [
  ["IFCWALL", "стена"],
  ["IFCDOOR", "дверь"],
  ["IFCWINDOW", "окно"],
  ["IFCSLAB", "плита"],
  ["IFCCOVERING", "отделка"],
  ["IFCROOF", "кровля"],
  ["IFCFURNI", "мебель"],
  ["IFCGEOGRAPHICELEMENT", "озеленение"],
  ["IFCRAILING", "ограждение"],
];

export interface PickedNode {
  type: string;
  name?: string;
  metadata?: Record<string, unknown> | null;
  asset?: { id?: string; name?: string } | null;
}

/** What the thing itself is, in Russian. */
export function thingName(node: PickedNode): string {
  if (node.type === "item") {
    // the catalog id, or a user copy of it (id + "-" + 8 characters)
    const id = (node.asset?.id ?? "").replace(/-[a-z0-9]{8}$/, "");
    const name = ITEM_NAMES_RU[node.asset?.id ?? ""] ?? ITEM_NAMES_RU[id] ?? node.asset?.name ?? "предмет";
    return name.charAt(0).toLowerCase() + name.slice(1);
  }
  if (KIND_NAMES[node.type]) return KIND_NAMES[node.type];
  const ifcType = String(node.metadata?.ifcType ?? "").toUpperCase();
  const ifc = IFC_NAMES.find(([prefix]) => ifcType.startsWith(prefix));
  if (ifc) return ifc[1];
  return node.name || "элемент";
}

/** Ray casting: is (x, z) inside the polygon [[x, z], …]? */
export function insidePolygon(x: number, z: number, polygon: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, zi] = polygon[i];
    const [xj, zj] = polygon[j];
    if (zi > z !== zj > z && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}

export interface RoomShape {
  name: string;
  polygon: [number, number][];
}

/** «Кухня · стена»; outside every room the plot is named instead. */
export function placeName(node: PickedNode, local: { x: number; z: number } | null, rooms: RoomShape[]): string {
  const thing = thingName(node);
  if (node.metadata?.[SITE_CONTEXT_FLAG]) return `Участок · ${thing}`;
  const room = local ? rooms.find((r) => insidePolygon(local.x, local.z, r.polygon)) : undefined;
  return room ? `${room.name} · ${thing}` : thing.charAt(0).toUpperCase() + thing.slice(1);
}
