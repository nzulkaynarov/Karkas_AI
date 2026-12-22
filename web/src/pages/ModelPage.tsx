import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Box, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";

import { BaseGeometryConfirmDialog } from "@/components/BaseGeometryConfirmDialog";
import { PageHeader } from "@/components/layout";
import { ModelCheckoutPanel } from "@/components/ModelCheckout";
import { ModelFilePanel } from "@/components/ModelFile";
import { ModelPlan } from "@/components/ModelPlan";
import { OwnModelsSection, PhotoSection, TakeoffSection } from "@/components/PascalWork";
import { MaterialsBoard, ViewsBoard } from "@/components/RoomViews";
import { PascalViewer, pascalUrl } from "@/components/PascalViewer";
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
import { useIsPhone } from "@/lib/useIsPhone";

const TABS = [
  ["3d", "3D"],
  ["plan", "План"],
  ["photos", "Фото"],
  ["takeoff", "Ведомость по модели"],
  ["own", "Свои модели"],
  ["views", "Виды"],
  ["materials", "Материалы"],
] as const;
type ModelTab = (typeof TABS)[number][0];

function isTab(value: string | null): value is ModelTab {
  return TABS.some(([id]) => id === value);
}

/**
 * «Модель»: the house on its plot in one place — the Pascal 3D model, the plan with issues and
 * element cards, photos and the takeoff from the model, own models. `?tab=` picks the view;
 * `?issue=` and `?element=` open the plan on that issue or opening.
 */
export function ModelPage() {
  const qc = useQueryClient();
  const { user } = useAuth();
  const isGip = hasRole(user, "gip");
  const phone = useIsPhone();
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab");
  // `?step=2` is the former wizard's scene step, which held the plan.
  // «Материалы» is the team's: the client's link to it opens the model itself.
  const allowed = isTab(requested) && (requested !== "materials" || hasRole(user, "foreman"));
  const tab: ModelTab = allowed
    ? requested
    : params.get("issue") || params.get("element") || params.get("step") === "2"
      ? "plan"
      : "3d";

  const pascalQ = useQuery({ queryKey: ["pascal"], queryFn: () => api.pascal() });
  const geometryQ = useQuery({ queryKey: ["geometry"], queryFn: api.getGeometry });
  const editor = pascalQ.data?.can_edit ? pascalUrl(pascalQ.data, "editor") : null;
  const stale = geometryQ.data?.stale_artifacts ?? [];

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
        sub="Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение."
        actions={
          // The editor: the lead engineer, and the lead of the design section (furniture,
          // light, finishes); rebuilding the house stays with the lead engineer.
          (isGip || editor) && (
            <>
              {editor && (
                <Button asChild variant="secondary">
                  <a href={editor}>
                    <Box aria-hidden="true" />
                    Открыть редактор
                  </a>
                </Button>
              )}
              {isGip && (
                <Button
                  variant="secondary"
                  loading={rebuildM.isPending}
                  onClick={() => setConfirmRebuild(true)}
                >
                  <RefreshCw aria-hidden="true" />
                  Пересобрать модель
                </Button>
              )}
            </>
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
          {TABS.filter(([id]) => id !== "materials" || hasRole(user, "foreman")).map(([id, label]) => (
            <TabsTrigger key={id} value={id}>
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="3d" className="pt-6">
          {/* Beside the model, at a computer: the project in one's own editor (plan К11), the file for
              Blender. The client has neither, and the model takes the whole width. */}
          <div className="flex flex-col items-start gap-6 lg:flex-row">
            <div className="w-full min-w-0 flex-1">
              <PascalViewer access={pascalQ.data ?? null} />
            </div>
            {!phone && hasRole(user, "foreman") && (
              <div className="flex w-full min-w-0 flex-col gap-6 lg:w-95 lg:shrink-0">
                <ModelCheckoutPanel />
                <ModelFilePanel />
              </div>
            )}
          </div>
        </TabsContent>
        <TabsContent value="plan" className="pt-6">
          <ModelPlan />
        </TabsContent>
        <TabsContent value="photos" className="pt-6">
          <PhotoSection />
        </TabsContent>
        <TabsContent value="takeoff" className="pt-6">
          <TakeoffSection />
        </TabsContent>
        <TabsContent value="own" className="pt-6">
          <OwnModelsSection />
        </TabsContent>
        <TabsContent value="views" className="pt-6">
          <ViewsBoard />
        </TabsContent>
        <TabsContent value="materials" className="pt-6">
          <MaterialsBoard />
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
