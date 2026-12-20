// Hidden layers, applied to the 3D objects (not to the scene): mounted inside the editor's
// canvas through `viewerSceneSlot`. The editor sets `visible` on an object only when its node
// changes, so each frame the hidden ones are put back to hidden and the shown ones restored.
import { sceneRegistry, useScene } from "@pascal-app/core";
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useSyncExternalStore } from "react";

import { hiddenNodeIds, type LayerId, type LayerNode } from "./layers";

type Listener = () => void;
let hiddenLayers: ReadonlySet<LayerId> = new Set();
const listeners = new Set<Listener>();

export const layerStore = {
  get: (): ReadonlySet<LayerId> => hiddenLayers,
  toggle(layer: LayerId): void {
    const next = new Set(hiddenLayers);
    if (next.has(layer)) next.delete(layer);
    else next.add(layer);
    hiddenLayers = next;
    for (const l of listeners) l();
  },
  set(layers: Iterable<LayerId>): void {
    hiddenLayers = new Set(layers);
    for (const l of listeners) l();
  },
  subscribe(listener: Listener): () => void {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  },
};

export function useHiddenLayers(): ReadonlySet<LayerId> {
  return useSyncExternalStore(layerStore.subscribe, layerStore.get);
}

export function LayerVisibility() {
  const layers = useHiddenLayers();
  const nodes = useScene((s) => s.nodes) as unknown as Record<string, LayerNode & { visible?: boolean }>;
  const hidden = useMemo(() => hiddenNodeIds(nodes, layers), [nodes, layers]);
  const invalidate = useThree((s) => s.invalidate);
  const applied = useRef<Set<string>>(new Set());

  useEffect(() => {
    // Shown again: back to what the node itself says.
    for (const id of applied.current) {
      if (hidden.has(id)) continue;
      const object = sceneRegistry.nodes.get(id);
      if (object) object.visible = nodes[id]?.visible !== false;
    }
    applied.current = hidden;
    invalidate();
  }, [hidden, nodes, invalidate]);

  useFrame(() => {
    for (const id of hidden) {
      const object = sceneRegistry.nodes.get(id);
      if (object?.visible) object.visible = false;
    }
  });
  return null;
}
