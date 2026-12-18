import { useScene } from "@pascal-app/core";
import { GlbScene, Viewer, configureViewer } from "@pascal-app/viewer";
import { useEffect, useMemo } from "react";

interface PascalWebGpuCanvasProps {
  glbPath: string;
  onRenderError?: (message: string) => void;
}

/**
 * Isolated singleton wrapper around @pascal-app/viewer (WebGPU).
 * Loaded lazily ONLY on browsers that advertise navigator.gpu.
 * Enforces read-only lease and same-origin asset resolution per
 * docs/ECOSYSTEM_INTEGRATION_SPEC.md Anti-Footgun Rules 3 & 4.
 */
export function PascalWebGpuCanvas({ glbPath, onRenderError }: PascalWebGpuCanvasProps) {
  const absoluteUrl = useMemo(() => {
    if (glbPath.startsWith("http://") || glbPath.startsWith("https://")) {
      return glbPath;
    }
    return `${window.location.origin}${glbPath.startsWith("/") ? "" : "/"}${glbPath}`;
  }, [glbPath]);

  useEffect(() => {
    const assetsBase =
      (import.meta.env.VITE_PASCAL_ASSETS_URL as string | undefined) || window.location.origin;
    configureViewer({ assetsBaseUrl: assetsBase });

    const sceneState = useScene.getState();
    sceneState.setReadOnly(true);

    return () => {
      // Release scene resources when unmounting the singleton viewer
      useScene.getState().unloadScene();
    };
  }, []);

  return (
    <div className="relative h-[420px] w-full overflow-hidden rounded-xl border border-stone-200 bg-slate-950">
      <Viewer
        selectionManager="custom"
        maxFps={30}
        onRenderError={(err) => {
          const msg = err instanceof Error ? err.message : "Ошибка WebGPU-рендера Pascal";
          onRenderError?.(msg);
        }}
      >
        <GlbScene url={absoluteUrl} />
      </Viewer>
      <div className="pointer-events-none absolute left-3 top-3 rounded-full bg-slate-900/80 px-3 py-1 text-xs font-medium text-white backdrop-blur">
        Pascal Viewer · Read-Only Lease
      </div>
    </div>
  );
}

export default PascalWebGpuCanvas;
