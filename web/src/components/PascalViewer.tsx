import { AlertTriangle } from "lucide-react";

import type { PascalAccess } from "@/types/api";

/**
 * The stock Pascal editor (ГИП) or the project's viewer (everyone else) behind the portal
 * gateway, on its own https port of this host. Null when it is not set up, or on a plain-http
 * page: the gateway shares the sign-in only with the https portal.
 */
export function pascalUrl(access: PascalAccess | null, kind: "editor" | "viewer"): string | null {
  if (!access?.available || !access.port || !window.isSecureContext) return null;
  const path = kind === "editor" ? access.editor_path : access.viewer_path;
  return `https://${window.location.hostname}:${access.port}${path}`;
}

/** Pascal's own viewer (`/embed`), as it is: levels, rooms, 2D/3D, walk-through. */
export function PascalViewer({ access }: { access: PascalAccess | null }) {
  const viewer = pascalUrl(access, "viewer");
  if (!viewer) {
    return (
      <div className="flex items-start gap-2 rounded-lg border border-attention-tint bg-attention-tint p-4 text-body-sm text-attention-ink">
        <AlertTriangle className="mt-1 size-4 shrink-0" aria-hidden="true" />
        <p>
          {access && !access.available
            ? "3D-модель Pascal на сервере не настроена — сообщите ГИП."
            : "3D-модель открывается только по защищённому адресу портала (https)."}
          {!window.isSecureContext && access?.portal_https_port && (
            <>
              {" "}
              <a
                className="font-medium underline"
                href={`https://${window.location.hostname}:${access.portal_https_port}/model`}
              >
                Открыть портал по https
              </a>
            </>
          )}
        </p>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <iframe
        src={viewer}
        title="3D-модель усадьбы (Pascal)"
        className="h-140 w-full rounded-lg border border-line bg-sunken"
        allow="fullscreen; xr-spatial-tracking"
      />
      <div className="flex flex-wrap gap-3 text-body-sm">
        <a className="underline" href={viewer} target="_blank" rel="noreferrer">
          Открыть во весь экран
        </a>
      </div>
    </div>
  );
}
