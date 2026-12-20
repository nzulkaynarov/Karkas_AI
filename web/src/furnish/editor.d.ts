// Types for the parts of @pascal-app/editor the furnish page uses. The package ships its
// TypeScript sources, which our strict tsc would otherwise check as project code
// (tsconfig maps the module here; Vite still bundles the real package).
declare module "@pascal-app/editor" {
  import type { ComponentType, ReactNode } from "react";

  export interface CatalogItem {
    id: string;
    name: string;
    category: string;
    thumbnail?: string;
    src?: string;
    floorPlanUrl?: string;
    [key: string]: unknown;
  }
  export const CATALOG_ITEMS: CatalogItem[];

  export type SceneGraph = { nodes: Record<string, unknown>; rootNodeIds: string[]; [key: string]: unknown };
  export type SaveStatus = string;

  export interface EditorProps {
    locale?: string;
    layoutVersion?: "v1" | "v2";
    appMenuButton?: ReactNode;
    sidebarTop?: ReactNode;
    projectId?: string | null;
    projectName?: string | null;
    guardAgainstSceneWipe?: boolean;
    onLoad?: () => Promise<SceneGraph | null>;
    onSave?: (scene: SceneGraph, options?: { keepalive?: boolean }) => Promise<void>;
    onSaveStatusChange?: (status: SaveStatus) => void;
    isLoading?: boolean;
    loadingSlot?: ReactNode;
    viewerBanner?: ReactNode;
    onLoaderChange?: (visible: boolean) => void;
    /** v1 sidebar: extra rail entries with their panels. */
    extraSidebarPanels?: { id: string; icon: ReactNode; label: string; component: ComponentType }[];
  }

  /** The item catalog browser (furniture, sanitary, lights); placing an item arms the item tool. */
  export const ItemsPanel: ComponentType<{ showSourceFilter?: boolean; showTagFilters?: boolean }>;
  export function showSidebarPanel(id: string): void;
  export const Editor: ComponentType<EditorProps>;

  /** Editor UI store: `site` shows only site tools; `building` has walls, openings, items. */
  export const useEditor: {
    getState(): {
      phase: "site" | "building";
      setPhase(phase: "site" | "building"): void;
      /** First-person walkthrough: collisions with walls and items, E opens doors, Esc exits. */
      setFirstPersonMode(enabled: boolean): void;
      setFirstPersonMovementMode(mode: "walk" | "drone"): void;
    };
  };
}
