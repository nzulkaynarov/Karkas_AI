// The editor's item catalog with Russian names. Pascal ships the names as plain English
// strings (not i18n messages), so the page hands its ItemsPanel a renamed copy; the English
// name stays a search tag, and catalog ids (used by layers and the scene) do not change.
import { CATALOG_ITEMS, type CatalogItem } from "@pascal-app/editor";

import { ITEM_NAMES_RU } from "./itemNamesRu";

let catalog: CatalogItem[] | null = null;

/**
 * Built on first use, not at import: the page points the catalog's pictures and models at the
 * local mirror first (main.tsx), and the copy must carry those local addresses.
 */
export function russianCatalog(): CatalogItem[] {
  catalog ??= CATALOG_ITEMS.map((item) => {
    const ru = ITEM_NAMES_RU[item.id];
    if (!ru) return item;
    const tags = Array.isArray(item.tags) ? (item.tags as string[]) : [];
    return { ...item, name: ru, tags: [...tags, item.name.toLowerCase(), ru.toLowerCase()] };
  });
  return catalog;
}
