import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Link } from "react-router-dom";

import { Badge, Button, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { formatBytes, formatDay } from "@/lib/utils";
import type { ModelExportView } from "@/types/api";

function stateText(v: ModelExportView): string {
  switch (v.state) {
    case "building":
      return `Собирается из версии ${v.version}. Страницу можно закрыть`;
    case "ready":
      return `Версия ${v.version}, собран ${v.built_at ? formatDay(v.built_at, true) : ""}, ${formatBytes(v.size_bytes ?? 0)}`;
    case "outdated":
      return `Собран из версии ${v.version}, а сейчас ${v.project_version}`;
    case "failed":
      return `Не собрался: ${v.error}. Попробуйте позже`;
    default:
      return "Дом с мебелью и светильниками. Портал соберёт файл за 1–3 минуты";
  }
}

/** «Модель для Blender»: the master project as a GLB file, built on request. */
export function ModelFilePanel() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["model-export"],
    queryFn: api.modelExport,
    refetchInterval: (query) => (query.state.data?.state === "building" ? 5_000 : 60_000),
  });
  const buildM = useMutation({
    mutationFn: api.buildModelExport,
    onSuccess: (view) => qc.setQueryData(["model-export"], view),
  });
  const view = q.data;
  if (!view) return null;
  return (
    <Panel title="Модель для Blender">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-label text-ink">Файл GLB</p>
          <p className="text-body-sm text-ink-2">{stateText(view)}</p>
          {buildM.isError && <p className="text-body-sm text-danger-ink">{buildM.error.message}</p>}
        </div>
        <div className="shrink-0">
          {view.state === "building" ? (
            <Badge variant="info">В работе</Badge>
          ) : view.state === "ready" ? (
            <Button asChild size="sm" variant="secondary">
              <a href="/api/pascal/export/model.glb" download>
                <Download aria-hidden="true" />
                Скачать
              </a>
            </Button>
          ) : (
            <Button size="sm" variant="secondary" loading={buildM.isPending} onClick={() => buildM.mutate()}>
              {view.state === "outdated" ? "Собрать заново" : "Собрать"}
            </Button>
          )}
        </div>
      </div>
      <p className="text-body-sm text-ink-2">
        Светильники в файле есть как предметы, источники света поставьте в Blender сами. Готовый рендер
        загрузите в «Виды».
      </p>
      <Link to="/source?tab=measurements" className="text-body-sm text-brand underline">
        Дом и участок для FreeCAD — в «Исходных»
      </Link>
    </Panel>
  );
}
