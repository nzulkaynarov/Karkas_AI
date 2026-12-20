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
    /** A shot taken in capture mode: the rendered frame and the camera it was framed with. */
    onThumbnailCapture?: (blob: Blob, camera: SnapshotCameraData) => void;
    /** v1 sidebar: extra rail entries with their panels. */
    extraSidebarPanels?: { id: string; icon: ReactNode; label: string; component: ComponentType }[];
    /** React Three Fiber children mounted inside the 3D viewer's canvas. */
    viewerSceneSlot?: ReactNode;
  }

  export interface SnapshotCameraData {
    position: [number, number, number];
    quaternion?: [number, number, number, number];
    fov?: number;
    target: [number, number, number] | null;
    type?: "perspective" | "orthographic";
    resolution?: { w: number; h: number };
  }

  /** The item catalog browser (furniture, sanitary, lights); placing an item arms the item tool. */
  export const ItemsPanel: ComponentType<{
    items?: CatalogItem[];
    showSourceFilter?: boolean;
    showTagFilters?: boolean;
  }>;
  export function showSidebarPanel(id: string): void;
  /** Arms placement of a catalog item, as a click in the catalog does. */
  export function activateCatalogItem(item: CatalogItem): void;
  /** The Build panel's tile grid and tile (isometric icon over its name). */
  export const BuildToolGrid: ComponentType<{ children: ReactNode; columns: 3 | 4 }>;
  export const BuildToolTile: ComponentType<
    Omit<React.ComponentPropsWithoutRef<"button">, "children" | "type"> & {
      active: boolean;
      badge?: ReactNode;
      iconSrc: string;
      label: string;
      size?: "lg" | "sm";
      tone?: "primary" | "neutral";
    }
  >;
  export const Editor: ComponentType<EditorProps>;

  /** Editor UI store: `site` shows only site tools; `building` has walls, openings, items. */
  export interface EditorState {
    phase: "site" | "building";
    /** 3D, the 2D plan, or the plan beside 3D. */
    viewMode: "3d" | "2d" | "split";
    setViewMode(mode: "3d" | "2d" | "split"): void;
    setPhase(phase: "site" | "building"): void;
    /** Active editor mode and build tool (a structure tool id such as "duct-segment"). */
    mode: string;
    tool: string | null;
    /** The catalog item armed for placement. */
    selectedItem: CatalogItem | null;
    setMode(mode: "select" | "build"): void;
    setTool(tool: string | null): void;
    /** First-person walkthrough: collisions with walls and items, E opens doors, Esc exits. */
    setFirstPersonMode(enabled: boolean): void;
    setFirstPersonMovementMode(mode: "walk" | "drone"): void;
    /** Export of the scene as shown; `download: false` returns the file instead. */
    modelExport:
      | ((
          format: "glb",
          options?: { download?: boolean; onlyVisible?: boolean; excludedNodeTypes?: readonly string[] },
        ) => Promise<{ blob: Blob } | null>)
      | null;
  }
  export const useEditor: {
    <T>(selector: (state: EditorState) => T): T;
    getState(): EditorState;
  };
}
