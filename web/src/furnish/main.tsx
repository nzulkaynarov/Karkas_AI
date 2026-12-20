import { loadPlugin } from "@pascal-app/core";
import { CATALOG_ITEMS } from "@pascal-app/editor";
import { builtinPlugin } from "@pascal-app/nodes";
import { configureViewer } from "@pascal-app/viewer";
import { addCollection, type IconifyJSON } from "@iconify/react";
import { useGLTF } from "@react-three/drei";
import { createRoot } from "react-dom/client";

import { FurnishApp } from "./FurnishApp";
import "./styles.css";

/** Local mirror (scripts/mirror_pascal_assets.py): the editor fetches nothing from outside. */
export const ASSETS = "/pascal-assets";
const ITEM_STORAGE = "https://byrpxoiotywskoojsrzd.supabase.co/storage/v1/object/public/items/";

function useLocalMirror(): void {
  configureViewer({
    assetsBaseUrl: ASSETS,
    iconsBaseUrl: `${ASSETS}/icons`,
    sfxBaseUrl: `${ASSETS}/sfx`,
    decoders: { dracoPath: `${ASSETS}/draco/`, basisPath: `${ASSETS}/basis/` },
  });
  // drei's GLTF loader has its own Draco default (gstatic.com).
  useGLTF.setDecoderPath(`${ASSETS}/draco/`);
  for (const item of CATALOG_ITEMS) {
    for (const key of ["thumbnail", "src", "floorPlanUrl"] as const) {
      const url = item[key];
      if (typeof url === "string" && url.startsWith(ITEM_STORAGE)) {
        // Relative to the asset base: the viewer prefixes assetsBaseUrl itself.
        item[key] = `/items/${url.slice(ITEM_STORAGE.length)}`;
      }
    }
  }
}

async function registerIcons(): Promise<void> {
  try {
    const res = await fetch(`${ASSETS}/iconify.json`);
    if (res.ok) for (const collection of (await res.json()) as IconifyJSON[]) addCollection(collection);
  } catch {
    // icons fall back to empty glyphs; the editor still works
  }
}

useLocalMirror();
await Promise.all([registerIcons(), loadPlugin(builtinPlugin)]);
createRoot(document.getElementById("root")!).render(<FurnishApp />);
