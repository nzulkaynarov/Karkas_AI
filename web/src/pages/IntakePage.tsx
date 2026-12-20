import "@google/model-viewer";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Box,
  CheckCircle2,
  Download,
  FileUp,
  Lock,
  Play,
  RefreshCw,
} from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import {
  Badge,
  Button,
  Card,
  Dialog,
  Input,
  Textarea,
  formatBytes,
} from "@/components/ui";
import { api } from "@/lib/api";
import type { IntakeCategory, IntakeFileItem } from "@/types/api";

const passportSchema = z.object({
  object_name: z.string().min(1, "Укажите название объекта"),
  project_code: z.string().min(1, "Укажите код проекта"),
  owner_name: z.string().min(1, "Укажите ГИП / владельца"),
  site_manager: z.string().default("[TBD]"),
  location: z.string().min(1, "Укажите локацию и регион"),
  standards: z.string().default("[TBD]"),
  structural_constraints: z.string().default("[TBD]"),
  utility_limits: z.string().default("[TBD]"),
  budget_cap: z.string().default("[TBD]"),
  reserve_pct: z.string().default("10-15%"),
  target_packages: z.string().default("PKG_01_Electrical, PKG_03_Fabrication"),
});

type PassportFormValues = z.infer<typeof passportSchema>;

const CATEGORY_LABELS: Record<IntakeCategory, string> = {
  inputs_measurements: "Модель (SketchUp/IFC/DXF/GLB) и обмеры",
  site_photos: "Фото с объекта",
  equipment_datasheets: "Паспорта оборудования (PDF)",
};

export function IntakePage() {
  const qc = useQueryClient();
  const [uploadCategory, setUploadCategory] = React.useState<IntakeCategory>("inputs_measurements");
  const [feedback, setFeedback] = React.useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [pendingOverwriteFile, setPendingOverwriteFile] = React.useState<string | null>(null);
  const [previewMode, setPreviewMode] = React.useState<"estate" | "eh">("eh");

  const passportQ = useQuery({ queryKey: ["passport"], queryFn: api.getPassport });
  const filesQ = useQuery({ queryKey: ["intakeFiles"], queryFn: api.listIntakeFiles });
  const geometryQ = useQuery({ queryKey: ["geometry"], queryFn: api.getGeometry });

  const form = useForm<PassportFormValues>({
    resolver: zodResolver(passportSchema),
    defaultValues: {
      object_name: "",
      project_code: "",
      owner_name: "",
      site_manager: "",
      location: "",
      standards: "",
      structural_constraints: "",
      utility_limits: "",
      budget_cap: "",
      reserve_pct: "10-15%",
      target_packages: "PKG_01_Electrical, PKG_03_Fabrication",
    },
  });

  React.useEffect(() => {
    if (passportQ.data) {
      form.reset({
        object_name: passportQ.data.object_name,
        project_code: passportQ.data.project_code,
        owner_name: passportQ.data.owner_name,
        site_manager: passportQ.data.site_manager,
        location: passportQ.data.location,
        standards: passportQ.data.standards,
        structural_constraints: passportQ.data.structural_constraints,
        utility_limits: passportQ.data.utility_limits,
        budget_cap: passportQ.data.budget_cap,
        reserve_pct: passportQ.data.reserve_pct,
        target_packages: passportQ.data.target_packages,
      });
    }
  }, [passportQ.data, form]);

  const savePassportM = useMutation({
    mutationFn: api.updatePassport,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["passport"] });
      setFeedback({ type: "ok", text: "Паспорт объекта сохранён в 00_MASTER_CONTEXT/project_passport.md" });
    },
    onError: (err: Error) => setFeedback({ type: "err", text: err.message }),
  });

  const uploadM = useMutation({
    mutationFn: ({ category, file }: { category: IntakeCategory; file: File }) =>
      api.uploadIntakeFile(category, file),
    onSuccess: (item) => {
      void qc.invalidateQueries({ queryKey: ["intakeFiles"] });
      setFeedback({ type: "ok", text: `Файл ${item.name} загружен в ${item.category}.` });
    },
    onError: (err: Error) => setFeedback({ type: "err", text: err.message }),
  });

  const importGeomM = useMutation({
    mutationFn: ({ filename, force }: { filename: string; force: boolean }) =>
      api.importGeometry(filename, force),
    onSuccess: () => {
      setPendingOverwriteFile(null);
      void qc.invalidateQueries({ queryKey: ["geometry"] });
      setFeedback({
        type: "ok",
        text: "Базовая геометрия импортирована в 01_BASE_GEOMETRY/, сняты 4 ракурса и собран preview.glb.",
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", text: err.message }),
  });

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const fileList = e.target.files;
    if (!fileList || fileList.length === 0) return;
    Array.from(fileList).forEach((file) => {
      uploadM.mutate({ category: uploadCategory, file });
    });
    e.target.value = "";
  };

  const handleImportClick = (item: IntakeFileItem) => {
    if (geometryQ.data?.locked) {
      setPendingOverwriteFile(item.name);
      return;
    }
    importGeomM.mutate({ filename: item.name, force: false });
  };

  const tbdCount = passportQ.data?.tbd_fields.length ?? 0;
  const geom = geometryQ.data;
  const cadFiles = (filesQ.data ?? []).filter((f) => f.cad_importable);

  return (
    <div className="space-y-6">
      {feedback && (
        <div
          className={`flex items-center justify-between rounded-lg border px-4 py-3 text-body-sm ${
            feedback.type === "ok"
              ? "border-ok-tint bg-ok-tint text-ok-ink"
              : "border-danger-tint bg-danger-tint text-danger-ink"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="text-caption font-semibold underline"
          >
            Скрыть
          </button>
        </div>
      )}

      {/* Top row: Upload + Base Geometry */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="p-6 lg:col-span-5">
          <div className="flex items-center justify-between">
            <h2 className="text-h2 font-semibold text-ink">1. Загрузка модели и исходников</h2>
            <Badge variant="info">00_MASTER_CONTEXT</Badge>
          </div>
          <p className="mt-1 text-body-sm text-ink-2">
            Загрузите экспорт вашего дома из SketchUp Pro (<strong>IFC, DXF, DAE, OBJ, GLB</strong>)
            — а также исходный <code>.skp</code>, фото объекта и PDF-паспорта.
          </p>

          <div className="mt-4 space-y-3">
            <label className="block text-caption font-semibold uppercase tracking-wider text-ink-2">
              Папка назначения
            </label>
            <select
              value={uploadCategory}
              onChange={(e) => setUploadCategory(e.target.value as IntakeCategory)}
              className="w-full min-h-10 rounded-md border border-line-strong bg-surface px-3 text-body-sm"
            >
              {Object.entries(CATEGORY_LABELS).map(([val, label]) => (
                <option key={val} value={val}>
                  {label}
                </option>
              ))}
            </select>

            <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-line-strong bg-sunken p-6 text-center transition-colors hover:border-line-strong hover:bg-sunken">
              <FileUp className="size-8 text-ink-3" />
              <span className="mt-2 text-body-sm font-medium text-ink">
                {uploadM.isPending ? "Загрузка..." : "Выберите файл(ы) с компьютера"}
              </span>
              <span className="mt-1 text-caption text-ink-3">
                IFC, DXF, DAE, OBJ, GLB, STEP, SKP, PDF, PNG/JPG
              </span>
              <input type="file" multiple className="hidden" onChange={handleFileChange} />
            </label>
          </div>

          <div className="mt-6">
            <h3 className="text-caption font-semibold uppercase tracking-wider text-ink-3">
              Загруженные файлы ({filesQ.data?.length ?? 0})
            </h3>
            <div className="mt-2 max-h-64 space-y-2 overflow-y-auto pr-1">
              {(filesQ.data ?? []).length === 0 ? (
                <p className="rounded-md bg-sunken p-3 text-body-sm text-ink-3">
                  Пока пусто. Загрузите файл сконвертированного дома сюда.
                </p>
              ) : (
                (filesQ.data ?? []).map((item) => (
                  <div
                    key={`${item.category}-${item.name}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line p-3 text-body-sm"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium text-ink">{item.name}</div>
                      <div className="text-caption text-ink-3">
                        {item.category} · {formatBytes(item.size_bytes)}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {item.cad_importable && (
                        <Button
                          size="sm"
                          variant="primary"
                          loading={importGeomM.isPending}
                          onClick={() => handleImportClick(item)}
                        >
                          <Play className="size-3.5" />
                          В базу 3D
                        </Button>
                      )}
                      <a
                        href={item.download_url}
                        download
                        className="inline-flex min-h-control-sm items-center rounded-md border border-line px-3 text-caption font-medium text-ink-2 hover:bg-sunken"
                      >
                        <Download className="size-3.5" />
                      </a>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </Card>

        {/* Base Geometry & Closed-Loop Preview */}
        <Card className="p-6 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-h2 font-semibold text-ink">
                2. Базовая геометрия (Closed-Loop FreeCAD + Blender)
              </h2>
              <p className="text-body-sm text-ink-2">
                Единая эталонная оболочка дома в <code>01_BASE_GEOMETRY/</code> (единицы строго в мм).
              </p>
            </div>
            {geom?.locked ? (
              <Badge variant="ok">
                <Lock className="size-3.5" /> Зафиксировано (Read-Only)
              </Badge>
            ) : (
              <Badge variant="attention">Ожидает импорта модели</Badge>
            )}
          </div>

          {!geom?.imported ? (
            <div className="mt-6 rounded-lg border border-line bg-sunken p-6 text-center">
              <Box className="mx-auto size-10 text-ink-3" />
              <p className="mt-3 text-body-sm font-medium text-ink">
                Базовая геометрия ещё не собрана
              </p>
              <p className="mt-1 text-caption text-ink-3">
                {cadFiles.length > 0
                  ? `Нажмите «В базу 3D» напротив файла ${cadFiles[0].name} слева.`
                  : "Загрузите файл дома (.ifc, .dxf, .dae, .obj, .glb или .step) в блоке слева."}
              </p>
            </div>
          ) : (
            <div className="mt-4 space-y-4">
              {geom.report && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-md bg-sunken p-3 border border-line">
                    <div className="text-caption text-ink-3">Длина X (мм)</div>
                    <div className="text-h2 font-bold text-ink">
                      {geom.report.bbox_mm.x.toLocaleString("ru-RU")}
                    </div>
                  </div>
                  <div className="rounded-md bg-sunken p-3 border border-line">
                    <div className="text-caption text-ink-3">Ширина Y (мм)</div>
                    <div className="text-h2 font-bold text-ink">
                      {geom.report.bbox_mm.y.toLocaleString("ru-RU")}
                    </div>
                  </div>
                  <div className="rounded-md bg-sunken p-3 border border-line">
                    <div className="text-caption text-ink-3">Высота Z (мм)</div>
                    <div className="text-h2 font-bold text-ink">
                      {geom.report.bbox_mm.z.toLocaleString("ru-RU")}
                    </div>
                  </div>
                  <div className="rounded-md bg-sunken p-3 border border-line">
                    <div className="text-caption text-ink-3">Объектов / Площадь</div>
                    <div className="text-h2 font-bold text-ink">
                      {geom.report.objects_count} / {geom.report.area_m2} м²
                    </div>
                  </div>
                </div>
              )}

              {geom.report?.eh_status_summary && (
                <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-sunken px-3 py-2 text-caption">
                  <span className="font-semibold text-ink-2">Статусы размеров EH:</span>
                  <Badge variant="ok">
                    Замер: {geom.report.eh_status_summary["замер"] ?? 0}
                  </Badge>
                  <Badge variant="info">
                    Решение: {geom.report.eh_status_summary["решение"] ?? 0}
                  </Badge>
                  <Badge variant="attention">
                    Предварительно: {geom.report.eh_status_summary["предварительно"] ?? 0}
                  </Badge>
                  <Badge variant="danger">
                    SketchUp (нужен обмер): {geom.report.eh_status_summary["sketchup"] ?? 0}
                  </Badge>
                </div>
              )}

              {(geom.stale_artifacts?.length ?? 0) > 0 && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-md border border-attention-tint bg-attention-tint p-3 text-body-sm text-attention-ink"
                >
                  <AlertTriangle className="mt-1 size-4 shrink-0" />
                  <span>
                    Устарело после изменения базовой модели: {geom.stale_artifacts?.join(", ")}.
                    Обновится при следующей пересборке EH.
                  </span>
                </div>
              )}

              {(geom.preview_glb_url || geom.preview_eh_glb_url) && (
                <div className="space-y-2">
                  {geom.preview_glb_url && geom.preview_eh_glb_url && (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => setPreviewMode("eh")}
                        className={`min-h-control-sm rounded-md border px-3 text-caption font-semibold transition-colors ${
                          previewMode === "eh"
                            ? "border-brand bg-brand text-on-brand"
                            : "border-line bg-surface text-ink-2 hover:bg-sunken"
                        }`}
                      >
                        Старый дом EH — Очередь 1 ({geom.report?.preview_eh_glb_kb ?? 60} КБ)
                      </button>
                      <button
                        type="button"
                        onClick={() => setPreviewMode("estate")}
                        className={`min-h-control-sm rounded-md border px-3 text-caption font-semibold transition-colors ${
                          previewMode === "estate"
                            ? "border-brand bg-brand text-on-brand"
                            : "border-line bg-surface text-ink-2 hover:bg-sunken"
                        }`}
                      >
                        Вся усадьба ({geom.report?.preview_glb_kb ?? 744} КБ)
                      </button>
                    </div>
                  )}
                  <div className="overflow-hidden rounded-lg border border-line bg-sunken">
                    <model-viewer
                      src={
                        previewMode === "eh" && geom.preview_eh_glb_url
                          ? geom.preview_eh_glb_url
                          : (geom.preview_glb_url ?? geom.preview_eh_glb_url ?? "")
                      }
                      alt="3D модель объекта"
                      camera-controls
                      shadow-intensity="0.8"
                      style={{ width: "100%", height: "280px", backgroundColor: "var(--color-sunken)" }}
                    />
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {(
                  [
                    ["plan_e1", "План EH 1:50"],
                    ["cut_eh", "Срез EH z=1.5м"],
                    ["iso", "Изометрия участка"],
                    ["top", "План сверху"],
                    ["front", "Вид спереди"],
                    ["side", "Вид сбоку"],
                  ] as const
                ).map(([key, label]) =>
                  geom.views_urls[key] ? (
                    <a
                      key={key}
                      href={geom.views_urls[key]}
                      target="_blank"
                      rel="noreferrer"
                      className="group overflow-hidden rounded-md border border-line bg-surface"
                    >
                      <img
                        src={geom.views_urls[key]}
                        alt={label}
                        className="aspect-video w-full object-cover transition-transform group-hover:scale-105"
                      />
                      <div className="px-2 py-1 text-center text-caption font-medium text-ink-2">
                        {label}
                      </div>
                    </a>
                  ) : null,
                )}
              </div>
            </div>
          )}
        </Card>
      </div>

      {/* Passport Form */}
      <Card className="p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-h2 font-semibold text-ink">
              3. Паспорт пилотного объекта (<code>project_passport.md</code>)
            </h2>
            <p className="text-body-sm text-ink-2">
              Единый источник исходных ограничений. Поля с <code>[TBD]</code> подсвечены для заполнения.
            </p>
          </div>
          {tbdCount > 0 ? (
            <Badge variant="attention">
              <AlertTriangle className="size-3.5" /> Не заполнено полей: {tbdCount}
            </Badge>
          ) : (
            <Badge variant="ok">
              <CheckCircle2 className="size-3.5" /> Паспорт заполнен
            </Badge>
          )}
        </div>

        <form
          onSubmit={form.handleSubmit((vals) => savePassportM.mutate(vals))}
          className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3"
        >
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Название объекта *
            </label>
            <Input {...form.register("object_name")} placeholder="Каркасный дом Пилот-1" />
            {form.formState.errors.object_name && (
              <p className="mt-1 text-caption text-danger">
                {form.formState.errors.object_name.message}
              </p>
            )}
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">Код проекта *</label>
            <Input {...form.register("project_code")} placeholder="KRK-001" />
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              ГИП / Владелец проекта *
            </label>
            <Input {...form.register("owner_name")} placeholder="ФИО" />
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Прораб / PM на объекте
            </label>
            <Input {...form.register("site_manager")} />
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Локация / Регион *
            </label>
            <Input {...form.register("location")} placeholder="Город, сейсмика, климат" />
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Применимые нормы
            </label>
            <Input {...form.register("standards")} placeholder="ШНК / СП / ПУЭ / IEC" />
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Ограничения по сетям (кВт, бар)
            </label>
            <Input {...form.register("utility_limits")} placeholder="15 кВт 3 фазы, 3 бар" />
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Бюджетный лимит и резерв
            </label>
            <div className="flex gap-2">
              <Input {...form.register("budget_cap")} placeholder="Лимит" />
              <Input {...form.register("reserve_pct")} className="w-28" placeholder="15%" />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Целевые пакеты MVP
            </label>
            <Input {...form.register("target_packages")} />
          </div>
          <div className="md:col-span-2 lg:col-span-3">
            <label className="mb-1 block text-caption font-semibold text-ink-2">
              Конструктивные и архитектурные ограничения
            </label>
            <Textarea
              {...form.register("structural_constraints")}
              placeholder="Несущие стены, шаг стоек, высота потолков, проёмы..."
            />
          </div>

          <div className="flex items-center justify-end md:col-span-2 lg:col-span-3">
            <Button type="submit" loading={savePassportM.isPending}>
              Сохранить паспорт объекта
            </Button>
          </div>
        </form>
      </Card>

      {/* Poka-Yoke Lock Dialog for Base Geometry overwrite */}
      <Dialog
        open={pendingOverwriteFile !== null}
        onClose={() => setPendingOverwriteFile(null)}
        title="Переимпортировать базовую геометрию?"
        description="В 01_BASE_GEOMETRY/ уже есть зафиксированная модель base_shell.FCStd."
      >
        <div className="space-y-4">
          <div className="rounded-md border border-attention-tint bg-attention-tint p-3 text-body-sm text-attention-ink">
            Предыдущие файлы <code>01_BASE_GEOMETRY/</code> будут автоматически перенесены в{" "}
            <code>99_ARCHIVE/01_BASE_GEOMETRY/</code> перед импортом{" "}
            <strong>{pendingOverwriteFile}</strong>.
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setPendingOverwriteFile(null)}>
              Отмена
            </Button>
            <Button
              variant="danger"
              loading={importGeomM.isPending}
              onClick={() => {
                if (pendingOverwriteFile) {
                  importGeomM.mutate({ filename: pendingOverwriteFile, force: true });
                }
              }}
            >
              <RefreshCw className="size-4" />
              Архивировать и заменить
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
