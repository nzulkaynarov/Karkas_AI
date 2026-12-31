import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";

import { BaseGeometryConfirmDialog } from "@/components/BaseGeometryConfirmDialog";
import { PageHeader } from "@/components/layout";
import { ModelPlan } from "@/components/ModelPlan";
import { PlotModel } from "@/components/PlotModel";
import { MaterialsBoard, ViewsBoard } from "@/components/RoomViews";
import { WorkFiles } from "@/components/WorkFiles";
import {
  Badge,
  Button,
  Notice,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";

const TABS = [
  ["plan", "План"],
  ["3d", "3D"],
  ["views", "Виды"],
  ["materials", "Материалы"],
  ["files", "Файлы для работы"],
] as const;
/** The team's tabs: the client sees the plan and the approved views only. */
const TEAM_TABS: readonly string[] = ["3d", "materials", "files"];
type ModelTab = (typeof TABS)[number][0];

function isTab(value: string | null): value is ModelTab {
  return TABS.some(([id]) => id === value);
}

/**
 * «Модель»: the house in one place — the plan with issues and element cards, the room views and
 * the finishes, and the files people take into their own programs and return. `?tab=` picks the view; `?issue=` and `?element=` open the plan on that issue or
 * opening. `3d` is the model of the whole plot to turn on the page. The 3D editor left the
 * portal on 2026-12-23 (work plan, step 0): its former tabs (`photos`, `takeoff`, `own`) open
 * the plan.
 */
export function ModelPage() {
  const qc = useQueryClient();
  const { user } = useAuth();
  const isGip = hasRole(user, "gip");
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab");
  // `?step=2` is the former wizard's scene step, which held the plan.
  // «Материалы» is the team's: the client's link to it opens the model itself.
  const allowed = isTab(requested) && (!TEAM_TABS.includes(requested) || hasRole(user, "foreman"));
  const tab: ModelTab = allowed ? requested : "plan";

  const geometryQ = useQuery({ queryKey: ["geometry"], queryFn: api.getGeometry });
  const stale = geometryQ.data?.stale_artifacts ?? [];
  // A house that came as its author's file has no table of sizes to rebuild it from.
  const fromFile = Boolean(geometryQ.data?.house_file);

  const [confirmRebuild, setConfirmRebuild] = useState(false);
  const rebuildM = useMutation({
    mutationFn: () => api.triggerRebuild("all_eh", true),
    onSuccess: () => {
      setConfirmRebuild(false);
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: () => setConfirmRebuild(false),
  });

  // Scans opened from former links now live on «Исходные» → «Обмеры».
  const scan = params.get("scan");
  if (scan) return <Navigate to={`/source?tab=measurements&scan=${encodeURIComponent(scan)}`} replace />;

  return (
    <>
      <PageHeader
        title="Модель"
        sub={
          tab === "3d"
            ? "Дом и участок в объёме: поверните, приблизьте, выберите объект."
            : fromFile
              ? "План прочитан из файла дома. Новый файл дома возвращается во вкладке «Файлы для работы»."
              : "Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение."
        }
        actions={
          isGip && !fromFile && (
            <Button variant="secondary" loading={rebuildM.isPending} onClick={() => setConfirmRebuild(true)}>
              <RefreshCw aria-hidden="true" />
              Пересобрать модель
            </Button>
          )
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        {stale.length > 0 ? (
          <Badge variant="attention">Устарело после изменения модели: {stale.join(", ")}</Badge>
        ) : (
          geometryQ.data?.imported && <Badge variant="ok">Виды и превью собраны из текущей модели</Badge>
        )}
        {rebuildM.isSuccess && (
          <span role="status" className="text-body-sm text-ink-2">
            Пересборка поставлена в очередь: ход работы виден вверху страницы.
          </span>
        )}
      </div>
      {rebuildM.isError && (
        <Notice tone="danger" title="Пересборку не удалось поставить в очередь" className="mb-4">
          {rebuildM.error.message}
        </Notice>
      )}

      <Tabs
        value={tab}
        onValueChange={(value) =>
          setParams(
            (prev) => {
              const next = new URLSearchParams(prev);
              next.set("tab", value);
              return next;
            },
            { replace: true },
          )
        }
      >
        <TabsList aria-label="Виды модели">
          {/* Finishes are the team's work: the client sees only the approved views. */}
          {TABS.filter(([id]) => !TEAM_TABS.includes(id) || hasRole(user, "foreman")).map(([id, label]) => (
            <TabsTrigger key={id} value={id}>
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="plan" className="pt-6">
          <ModelPlan />
        </TabsContent>
        <TabsContent value="3d" className="pt-6">
          <PlotModel />
        </TabsContent>
        <TabsContent value="views" className="pt-6">
          <ViewsBoard />
        </TabsContent>
        <TabsContent value="materials" className="pt-6">
          <MaterialsBoard />
        </TabsContent>
        <TabsContent value="files" className="pt-6">
          <WorkFiles />
        </TabsContent>
      </Tabs>

      <BaseGeometryConfirmDialog
        open={confirmRebuild}
        actionLabel="Полная пересборка дома: модель, чертежи, ведомости и все пакеты"
        loading={rebuildM.isPending}
        onCancel={() => setConfirmRebuild(false)}
        onConfirm={() => rebuildM.mutate()}
      />
    </>
  );
}
