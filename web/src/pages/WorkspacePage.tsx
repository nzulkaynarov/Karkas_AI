import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  FileSpreadsheet,
  FileText,
  GitCompare,
  Layers,
  RefreshCw,
  ScanLine,
  Search,
  Upload,
  Zap,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { AiCopilotPanel } from "@/components/AiCopilotPanel";
import { BaseGeometryConfirmDialog } from "@/components/BaseGeometryConfirmDialog";
import { SceneViewport } from "@/components/SceneViewport";
import { Badge, Button, Card, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import type { JobRecord, RoomPlanPuzzleReport } from "@/types/api";

const STEPS = [
  { id: 1, title: "Паспорт и Очереди", subtitle: "EH / NH+SB, паспорта" },
  { id: 2, title: "Обмер LiDAR и 2D/3D", subtitle: "RoomPlan + Pascal Viewer" },
  { id: 3, title: "Чертежи и WireViz", subtitle: "PDF, SVG-жгуты, BOM" },
  { id: 4, title: "Ревизии и Выпуск", subtitle: "Светофор, QR, RFC" },
] as const;

const PKG_OPTIONS = [
  { id: "PKG_01_Electrical", label: "PKG_01 · Электрика" },
  { id: "PKG_04_General_Works", label: "PKG_04 · Обмер и Общестрой" },
  { id: "PKG_02_MEP_HVAC", label: "PKG_02 · ОВ / ВК / Газ" },
  { id: "PKG_03_Fabrication", label: "PKG_03 · Мебель / Цех" },
];

export function WorkspacePage() {
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const highlightIssueId = Number(searchParams.get("issue")) || null;
  const scanParam = searchParams.get("scan");
  const [step, setStep] = useState<1 | 2 | 3 | 4>(
    highlightIssueId || scanParam || searchParams.get("step") === "2" ? 2 : 1,
  );
  const [selectedRoom, setSelectedRoom] = useState<number | null>(null);
  const [selectedElement, setSelectedElement] = useState<string | null>(null);
  const { user } = useAuth();
  const [lidarRoom, setLidarRoom] = useState<number>(8);
  const [uploadedReport, setLidarReport] = useState<RoomPlanPuzzleReport | null>(null);
  // A scan opened from "Сегодня" (?scan=…) is shown until a new one is uploaded.
  const scansQ = useQuery({
    queryKey: ["lidar-scans"],
    queryFn: api.listLidarScans,
    enabled: Boolean(scanParam),
  });
  const lidarReport =
    uploadedReport ?? scansQ.data?.find((scan) => scan.scan_id === scanParam) ?? null;
  const [selectedPkg, setSelectedPkg] = useState<string>("PKG_01_Electrical");
  const [previewTab, setPreviewTab] = useState<"pdf" | "wireviz" | "bom">("pdf");
  const [activePdfSlot, setActivePdfSlot] = useState<string>("02_Drawings");
  const [bomSheetIdx, setBomSheetIdx] = useState<number>(0);
  const [datasheetQuery, setDatasheetQuery] = useState<string>("");
  const [mobileChatOpen, setMobileChatOpen] = useState<boolean>(false);
  const [banner, setBanner] = useState<string | null>(null);

  const passportQ = useQuery({ queryKey: ["passport"], queryFn: api.getPassport });
  const geometryQ = useQuery({ queryKey: ["geometry"], queryFn: api.getGeometry });
  const ehSectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const packagesQ = useQuery({ queryKey: ["packages"], queryFn: api.listPackages });
  const wirevizQ = useQuery({ queryKey: ["wireviz"], queryFn: api.listWireViz });
  const rfcsQ = useQuery({ queryKey: ["rfcs"], queryFn: api.listRfcs });
  const bomPreviewQ = useQuery({
    queryKey: ["bom-preview", selectedPkg],
    queryFn: () => api.getBomPreview(selectedPkg),
    enabled: step === 3,
  });
  const revDiffQ = useQuery({
    queryKey: ["rev-diff", selectedPkg],
    queryFn: () => api.getRevisionDiff(selectedPkg),
    enabled: step === 4,
  });
  const datasheetsQ = useQuery({
    queryKey: ["datasheets", datasheetQuery],
    queryFn: () => api.searchDatasheets(datasheetQuery),
    enabled: step === 1,
  });
  const budgetQ = useQuery({
    queryKey: ["budget"],
    queryFn: api.getBudget,
    enabled: step === 1,
  });
  const visualsQ = useQuery({
    queryKey: ["visuals"],
    queryFn: api.listVisuals,
    enabled: step === 2,
  });

  const refreshWorkspace = () => {
    void queryClient.invalidateQueries({ queryKey: ["geometry"] });
    void queryClient.invalidateQueries({ queryKey: ["eh-section"] });
    void queryClient.invalidateQueries({ queryKey: ["packages"] });
    void queryClient.invalidateQueries({ queryKey: ["budget"] });
    void queryClient.invalidateQueries({ queryKey: ["bom-preview"] });
    void queryClient.invalidateQueries({ queryKey: ["rev-diff"] });
    void queryClient.invalidateQueries({ queryKey: ["rfcs"] });
    void queryClient.invalidateQueries({ queryKey: ["jobs"] });
  };

  const handleJobQueued = (job: JobRecord) => {
    setBanner(`Задача в очереди: ${job.title}`);
    void queryClient.invalidateQueries({ queryKey: ["jobs"] });
  };

  const lidarDemoMut = useMutation({
    mutationFn: api.loadDemoLidar,
    onSuccess: (report) => {
      setLidarReport(report);
      setBanner(`Демо-скан RoomPlan загружен: сопоставлено позиций ${report.matches.length}`);
    },
  });

  const lidarUploadMut = useMutation({
    mutationFn: (file: File) => api.uploadLidarScan(file, lidarRoom),
    onSuccess: (report) => {
      setLidarReport(report);
      setBanner(`Скан ${report.filename} разобран: стен ${report.walls_count}, проёмов ${report.matches.length}`);
    },
  });

  // Base Geometry Lock: both actions below rewrite 01_BASE_GEOMETRY and need a ГИП confirmation.
  const [pendingBaseAction, setPendingBaseAction] = useState<
    { kind: "lidar"; scanId: string } | { kind: "rebuild" } | null
  >(null);

  const lidarDismissMut = useMutation({
    mutationFn: (scanId: string) => api.dismissLidarScan(scanId),
    onSuccess: () => {
      setLidarReport(null);
      void queryClient.invalidateQueries({ queryKey: ["lidar-scans"] });
      setBanner("Скан отклонён: размеры модели не изменились.");
    },
  });
  const lidarApplyMut = useMutation({
    mutationFn: (scanId: string) => api.applyLidarScan(scanId, true),
    onSuccess: (job) => {
      setPendingBaseAction(null);
      handleJobQueued(job);
      refreshWorkspace();
    },
    onError: (err: Error) => {
      setPendingBaseAction(null);
      setBanner(`Ошибка: ${err.message}`);
    },
  });

  const verifyBomMut = useMutation({
    mutationFn: (pkg: string) => api.verifyBom(pkg),
    onSuccess: (res) => {
      setBanner(
        res.ok
          ? `BOM проверен OK (${res.file}): листов ${res.checked_sheets.length}, формул SUM ${res.sum_formula_count}`
          : `Ошибки в BOM: ${res.errors.join("; ")}`,
      );
    },
  });

  const rebuildMut = useMutation({
    mutationFn: (target: "all_eh" | "packages_only") =>
      api.triggerRebuild(target, target === "all_eh"),
    onSuccess: (job) => {
      setPendingBaseAction(null);
      handleJobQueued(job);
    },
    onError: (err: Error) => {
      setPendingBaseAction(null);
      setBanner(`Ошибка: ${err.message}`);
    },
  });

  const activePkgSummary = useMemo(
    () => (packagesQ.data ?? []).find((p) => p.pkg === selectedPkg) ?? null,
    [packagesQ.data, selectedPkg],
  );

  const activePdfUrl = useMemo(() => {
    const files = activePkgSummary?.files ?? [];
    const match = files.find((f) => f.extension === ".pdf" && f.name.startsWith(activePdfSlot));
    const fallback = files.find((f) => f.extension === ".pdf");
    return match?.download_url ?? fallback?.download_url ?? null;
  }, [activePkgSummary, activePdfSlot]);

  const filteredOpenings = useMemo(() => {
    const rows = ehSectionQ.data?.opening_records ?? [];
    if (selectedRoom === null) return rows;
    return rows.filter((r) => r.room_nums.includes(selectedRoom));
  }, [ehSectionQ.data, selectedRoom]);

  const statusCounts = ehSectionQ.data?.status_summary ?? {};
  const totalStatus = Object.values(statusCounts).reduce((acc, n) => acc + n, 0) || 1;
  const verifiedCount = (statusCounts["замер"] ?? 0) + (statusCounts["решение"] ?? 0);
  const verifiedPct = Math.round((verifiedCount / totalStatus) * 100);

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_390px]">
      {/* Left Main Sequential Pipeline */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-2xl font-bold text-stone-900">Модель</h1>
          <Link
            to="/intake"
            className="inline-flex min-h-[44px] items-center text-sm font-semibold text-stone-700 underline hover:text-stone-900"
          >
            Паспорт и исходные файлы
          </Link>
        </div>
        {/* Stepper Bar */}
        <Card className="p-3">
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            {STEPS.map((s) => {
              const active = step === s.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setStep(s.id)}
                  className={`flex items-start gap-2.5 rounded-lg border px-3 py-2.5 text-left transition-colors cursor-pointer ${
                    active
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-stone-200 bg-stone-50 text-stone-800 hover:bg-stone-100"
                  }`}
                >
                  <span
                    className={`mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                      active ? "bg-emerald-500 text-slate-950" : "bg-white text-stone-700 border border-stone-300"
                    }`}
                  >
                    {s.id}
                  </span>
                  <div className="min-w-0">
                    <div className="truncate text-xs font-bold">{s.title}</div>
                    <div className={`truncate text-[11px] ${active ? "text-slate-300" : "text-stone-500"}`}>
                      {s.subtitle}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </Card>

        {banner && (
          <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-medium text-emerald-900">
            <span>{banner}</span>
            <button type="button" onClick={() => setBanner(null)} className="font-bold underline cursor-pointer">
              Скрыть
            </button>
          </div>
        )}

        {/* Mobile AI Drawer Button */}
        <div className="xl:hidden">
          <Button variant="outline" className="w-full" onClick={() => setMobileChatOpen((v) => !v)}>
            <Bot className="size-4" />
            {mobileChatOpen ? "Скрыть чат ИИ-ГИПа" : "Открыть чат ИИ-ГИПа (Live-правки)"}
          </Button>
          {mobileChatOpen && (
            <div className="mt-3">
              <AiCopilotPanel onJobQueued={handleJobQueued} onDataChanged={refreshWorkspace} />
            </div>
          )}
        </div>

        {/* STEP 1: Passport & Phases */}
        {step === 1 && (
          <div className="space-y-4">
            <Card className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <Badge variant="green">Активный объект · {passportQ.data?.project_code || "KRK-001"}</Badge>
                  <h1 className="mt-2 text-xl font-bold text-stone-900">
                    {passportQ.data?.object_name || "Дом мечты в Янгибазаре"}
                  </h1>
                  <p className="text-sm text-stone-600">{passportQ.data?.location || "Ташкент, пос. Янгибазар"}</p>
                </div>
                <Link to="/intake">
                  <Button variant="outline" size="sm">
                    Редактировать паспорт / Загрузка файлов
                  </Button>
                </Link>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-emerald-950">Очередь 1 · Старый дом EH</span>
                    <Badge variant="green">В работе</Badge>
                  </div>
                  <p className="mt-1.5 text-xs text-emerald-900">
                    13 000 × 10 300 мм (пом. 1–8 + Веранда 27.3 м²). Котельная 28 кВт + ВРУ на стене С6.
                  </p>
                  <p className="mt-2 text-xs font-semibold text-emerald-800">
                    Проверено размеров (замер/решение): {verifiedPct}% ({verifiedCount} из {totalStatus})
                  </p>
                </div>
                <div className="rounded-xl border border-sky-200 bg-sky-50/70 p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-sky-950">Очередь 2 · NH / Сауна / Бассейн</span>
                    <Badge variant="blue">План</Badge>
                  </div>
                  <p className="mt-1.5 text-xs text-sky-900">
                    Закладные гильзы ПНД Ø50 (22 м и 28 м) закладываются сейчас до отмостки EH.
                  </p>
                  <p className="mt-2 text-xs font-semibold text-sky-800">
                    Пакетов готово: {(packagesQ.data ?? []).filter((p) => p.completeness_pct === 100).length} / 4
                  </p>
                </div>
              </div>
            </Card>

            {budgetQ.data && Array.isArray(budgetQ.data.packages) && (
              <Card className="p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-base font-bold text-stone-900">
                      Сводная смета 04_BUDGET_AND_PROCUREMENT (Оч.1 + Оч.2 + резерв {budgetQ.data.contingency_pct ?? 15}%)
                    </h2>
                    <p className="text-xs text-stone-500">
                      Прямые затраты: ${(budgetQ.data.subtotal_usd ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} ·
                      Резерв: ${(budgetQ.data.reserve_usd ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} ·
                      Итого: <strong>${(budgetQ.data.grand_total_usd ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2 })}</strong>
                      {(budgetQ.data.pkg04_excluded_openings_usd ?? 0) > 0
                        ? ` (проёмы OP-* $${budgetQ.data.pkg04_excluded_openings_usd.toLocaleString("en-US", { minimumFractionDigits: 2 })} исключены из PKG_04 — учтены в PKG_03)`
                        : ""}
                    </p>
                  </div>
                  <a href="/api/budget/xlsx" download={budgetQ.data.xlsx_file}>
                    <Button size="sm" variant="outline">
                      <FileSpreadsheet className="size-3.5" />
                      Скачать {budgetQ.data.xlsx_file}
                    </Button>
                  </a>
                </div>
                <div className="overflow-x-auto rounded-lg border border-stone-200">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-stone-50 text-stone-600">
                      <tr>
                        <th className="px-2.5 py-2">Пакет</th>
                        <th className="px-2.5 py-2">Версия</th>
                        <th className="px-2.5 py-2 text-right">Оч.1 EH, $</th>
                        <th className="px-2.5 py-2 text-right">Оч.2 План, $</th>
                        <th className="px-2.5 py-2 text-right">Итого, $</th>
                        <th className="px-2.5 py-2 text-right">Полнота</th>
                      </tr>
                    </thead>
                    <tbody>
                      {budgetQ.data.packages.map((bp) => (
                        <tr key={bp.pkg} className="border-t border-stone-100">
                          <td className="px-2.5 py-1.5 font-semibold text-stone-900">
                            {bp.pkg}
                            <div className="text-[11px] font-normal text-stone-500">{bp.title}</div>
                          </td>
                          <td className="px-2.5 py-1.5">{bp.version || "—"}</td>
                          <td className="px-2.5 py-1.5 text-right">{bp.phase1_usd.toLocaleString("en-US", { minimumFractionDigits: 2 })}</td>
                          <td className="px-2.5 py-1.5 text-right">{bp.phase2_usd.toLocaleString("en-US", { minimumFractionDigits: 2 })}</td>
                          <td className="px-2.5 py-1.5 text-right font-semibold">{bp.total_usd.toLocaleString("en-US", { minimumFractionDigits: 2 })}</td>
                          <td className="px-2.5 py-1.5 text-right">
                            <Badge variant={bp.completeness_pct === 100 ? "green" : "amber"}>
                              {bp.completeness_pct}%
                            </Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            )}

            <Card className="p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-bold text-stone-900">Поиск по паспортам оборудования и фактам</h2>
                  <p className="text-xs text-stone-500">
                    Источник:{" "}
                    {datasheetsQ.data?.backend === "paperless"
                      ? "Paperless-ngx OCR"
                      : datasheetsQ.data?.backend === "docling_bge_m3"
                        ? "Docling / Ollama bge-m3 (RRF)"
                        : "Локальный архив equipment_datasheets/ + facts/"}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Search className="size-4 text-stone-400" />
                  <Input
                    value={datasheetQuery}
                    onChange={(e) => setDatasheetQuery(e.target.value)}
                    placeholder="Например: котёл, brief, eh_model..."
                    className="w-60"
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                {(datasheetsQ.data?.results ?? []).slice(0, 6).map((item, idx) => (
                  <div key={idx} className="rounded-lg border border-stone-200 bg-stone-50 p-3 text-xs">
                    <div className="font-semibold text-stone-900">{item.title}</div>
                    <p className="mt-1 line-clamp-2 text-stone-600">{item.snippet}</p>
                  </div>
                ))}
              </div>
            </Card>

            <div className="flex justify-end">
              <Button onClick={() => setStep(2)}>
                Далее: Обмер LiDAR и 2D/3D-Сцена
                <ArrowRight className="size-4" />
              </Button>
            </div>
          </div>
        )}

        {/* STEP 2: LiDAR RoomPlan & Unified 2D/3D Viewport */}
        {step === 2 && (
          <div className="space-y-4">
            <Card className="p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-bold text-stone-900">2D/3D-сцена Старого дома и участка</h2>
                  <p className="text-xs text-stone-500">
                    Единый синглтон Pascal Viewer (Read-Only Lease) + интерактивный срез +1200 мм + Touch GLB
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  loading={rebuildMut.isPending}
                  onClick={() => setPendingBaseAction({ kind: "rebuild" })}
                >
                  <RefreshCw className="size-3.5" />
                  Пересобрать EH (очередь)
                </Button>
              </div>
              <SceneViewport
                geometry={geometryQ.data}
                ehSection={ehSectionQ.data}
                selectedRoom={selectedRoom}
                onSelectRoom={setSelectedRoom}
                highlightIssueId={highlightIssueId}
                selectedElement={selectedElement}
                onSelectElement={setSelectedElement}
              />
            </Card>

            {(visualsQ.data ?? []).length > 0 && (
              <Card className="p-4 space-y-3">
                <div>
                  <h2 className="text-base font-bold text-stone-900">
                    Визуализация и Генплан D05_Visuals_Landscape (Blender 1920×1080)
                  </h2>
                  <p className="text-xs text-stone-500">
                    Чистовые рендеры из 01_BASE_GEOMETRY/ (Read-Only): нажмите на кадр для открытия в полном размере
                  </p>
                </div>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  {(visualsQ.data ?? []).map((v) => (
                    <a
                      key={v.id}
                      href={v.image_url}
                      target="_blank"
                      rel="noreferrer"
                      className="group overflow-hidden rounded-lg border border-stone-200 bg-stone-50 transition-colors hover:border-slate-400"
                    >
                      <img
                        src={v.image_url}
                        alt={v.title}
                        className="aspect-video w-full object-cover"
                      />
                      <div className="p-2.5">
                        <div className="text-xs font-bold text-stone-900 group-hover:text-sky-700">
                          {v.title}
                        </div>
                        <div className="mt-0.5 text-[11px] text-stone-500">{v.subtitle}</div>
                      </div>
                    </a>
                  ))}
                </div>
              </Card>
            )}

            {/* iPhone LiDAR RoomPlan Intake */}
            <Card className="p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ScanLine className="size-5 text-sky-700" />
                  <div>
                    <h2 className="text-base font-bold text-stone-900">Обмер iPhone LiDAR / Apple RoomPlan</h2>
                    <p className="text-xs text-stone-500">
                      Загрузите CapturedRoom.json, .usdz или .zip прямо с iPhone по Tailscale
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={lidarRoom}
                    onChange={(e) => setLidarRoom(Number(e.target.value))}
                    className="h-9 rounded-lg border border-stone-300 bg-white px-2.5 text-xs font-medium"
                  >
                    <option value={8}>пом. 8 · Кухня</option>
                    <option value={1}>пом. 1 · Детская</option>
                    <option value={2}>пом. 2 · Ванная</option>
                    <option value={3}>пом. 3 · Мастер-спальня</option>
                    <option value={5}>пом. 5 · Гостиная</option>
                    <option value={6}>пом. 6 · Котельная</option>
                    <option value={7}>пом. 7 · Душевая</option>
                  </select>
                  <label className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 text-xs font-medium hover:bg-stone-50">
                    <Upload className="size-3.5" />
                    Загрузить скан
                    <input
                      type="file"
                      accept=".json,.usdz,.zip"
                      className="hidden"
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (file) lidarUploadMut.mutate(file);
                      }}
                    />
                  </label>
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={lidarDemoMut.isPending}
                    onClick={() => lidarDemoMut.mutate()}
                  >
                    Демо-скан Кухни (пом. 8)
                  </Button>
                </div>
              </div>

              {lidarReport && (
                <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
                  <div className="flex items-start gap-2 text-xs text-amber-950">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-700" />
                    <span>{lidarReport.poka_yoke_notice}</span>
                  </div>
                  <div className="overflow-x-auto rounded-lg border border-stone-200 bg-white">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-stone-100 text-stone-700">
                        <tr>
                          <th className="px-2.5 py-2">Проём</th>
                          <th className="px-2.5 py-2">SketchUp (Ш×В / низ)</th>
                          <th className="px-2.5 py-2">LiDAR (Ш×В / низ)</th>
                          <th className="px-2.5 py-2">Δ мм</th>
                          <th className="px-2.5 py-2">Уверенность</th>
                        </tr>
                      </thead>
                      <tbody>
                        {lidarReport.matches.map((m) => (
                          <tr key={m.scan_id} className="border-t border-stone-100">
                            <td className="px-2.5 py-1.5 font-bold">{m.matched_mark || m.kind}</td>
                            <td className="px-2.5 py-1.5 text-stone-600">
                              {m.before_width_mm ?? "—"} × {m.before_height_mm ?? "—"} / {m.before_sill_mm ?? "—"}
                            </td>
                            <td className="px-2.5 py-1.5 font-semibold text-emerald-800">
                              {m.after_width_mm} × {m.after_height_mm} / {m.after_sill_mm}
                            </td>
                            <td className="px-2.5 py-1.5">
                              {m.delta_width_mm ?? 0} / {m.delta_height_mm ?? 0} / {m.delta_sill_mm ?? 0}
                            </td>
                            <td className="px-2.5 py-1.5">
                              <Badge variant={m.confidence === "high" ? "green" : "amber"}>
                                {m.confidence}
                              </Badge>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Button
                    size="sm"
                    variant="success"
                    loading={lidarApplyMut.isPending}
                    onClick={() =>
                      setPendingBaseAction({ kind: "lidar", scanId: lidarReport.scan_id })
                    }
                  >
                    <CheckCircle2 className="size-4" />
                    Принять замер и пересобрать проект
                  </Button>
                  {hasRole(user, "gip") && !lidarReport.applied_at && (
                    <Button
                      size="sm"
                      variant="outline"
                      className="ml-2"
                      loading={lidarDismissMut.isPending}
                      onClick={() => lidarDismissMut.mutate(lidarReport.scan_id)}
                    >
                      Отклонить скан
                    </Button>
                  )}
                </div>
              )}

              {/* Openings provenance table */}
              <div className="overflow-x-auto rounded-lg border border-stone-200">
                <table className="w-full text-left text-xs">
                  <thead className="bg-stone-50 text-stone-600">
                    <tr>
                      <th className="px-2.5 py-2">Марка</th>
                      <th className="px-2.5 py-2">Помещения</th>
                      <th className="px-2.5 py-2">Тип</th>
                      <th className="px-2.5 py-2">Ш × В, мм</th>
                      <th className="px-2.5 py-2">Низ, мм</th>
                      <th className="px-2.5 py-2">Статус</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredOpenings.slice(0, 18).map((o) => (
                      <tr key={o.record_id} className="border-t border-stone-100">
                        <td className="px-1 py-0.5 font-bold">
                          <button
                            type="button"
                            onClick={() => setSelectedElement(o.mark)}
                            className="min-h-[36px] rounded px-1.5 underline hover:bg-stone-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                            aria-label={`Карточка ${o.mark}`}
                          >
                            {o.mark}
                          </button>
                        </td>
                        <td className="px-2.5 py-1.5 text-stone-600">
                          {o.room_nums.map((n) => `пом.${n}`).join(", ") || "—"}
                        </td>
                        <td className="px-2.5 py-1.5">{o.fill_kind}</td>
                        <td className="px-2.5 py-1.5">
                          {o.width_mm} × {o.height_mm}
                        </td>
                        <td className="px-2.5 py-1.5">{o.sill_mm}</td>
                        <td className="px-2.5 py-1.5">
                          <Badge variant={o.status === "замер" ? "green" : "amber"}>{o.status}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>

            <div className="flex justify-between">
              <Button variant="outline" onClick={() => setStep(1)}>
                ← Назад
              </Button>
              <Button onClick={() => setStep(3)}>
                Далее: Чертежи, WireViz и BOM
                <ArrowRight className="size-4" />
              </Button>
            </div>
          </div>
        )}

        {/* STEP 3: Packages, Embedded PDF, WireViz SVG & Interactive BOM */}
        {step === 3 && (
          <div className="space-y-4">
            <Card className="p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap gap-1.5">
                  {PKG_OPTIONS.map((p) => (
                    <Button
                      key={p.id}
                      size="sm"
                      variant={selectedPkg === p.id ? "default" : "outline"}
                      onClick={() => {
                        setSelectedPkg(p.id);
                        setBomSheetIdx(0);
                      }}
                    >
                      {p.label}
                    </Button>
                  ))}
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={verifyBomMut.isPending}
                  onClick={() => verifyBomMut.mutate(selectedPkg)}
                >
                  <ClipboardCheck className="size-3.5" />
                  Проверить формулы BOM
                </Button>
              </div>

              <div className="flex flex-wrap gap-1.5 border-b border-stone-200 pb-2">
                <Button size="sm" variant={previewTab === "pdf" ? "secondary" : "ghost"} onClick={() => setPreviewTab("pdf")}>
                  <FileText className="size-3.5" />
                  Чертёж / ТЗ (PDF)
                </Button>
                <Button size="sm" variant={previewTab === "wireviz" ? "secondary" : "ghost"} onClick={() => setPreviewTab("wireviz")}>
                  <Zap className="size-3.5" />
                  Клеммы и Жгуты (WireViz SVG)
                </Button>
                <Button size="sm" variant={previewTab === "bom" ? "secondary" : "ghost"} onClick={() => setPreviewTab("bom")}>
                  <FileSpreadsheet className="size-3.5" />
                  Спецификация (BOM)
                </Button>
              </div>

              {previewTab === "pdf" && (
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-1.5">
                    {["02_Drawings", "01_TZ_and_RFQ", "03_Schematics_Bindings"].map((slot) => (
                      <Button
                        key={slot}
                        size="sm"
                        variant={activePdfSlot === slot ? "default" : "outline"}
                        onClick={() => setActivePdfSlot(slot)}
                      >
                        {slot}
                      </Button>
                    ))}
                  </div>
                  {activePdfUrl ? (
                    <iframe
                      title={activePdfSlot}
                      src={activePdfUrl}
                      className="h-[520px] w-full rounded-lg border border-stone-200 bg-stone-100"
                    />
                  ) : (
                    <div className="flex h-[240px] items-center justify-center rounded-lg border border-dashed border-stone-300 text-sm text-stone-500">
                      Для пакета {selectedPkg} PDF-файлы ещё не выпущены.
                    </div>
                  )}
                </div>
              )}

              {previewTab === "wireviz" && (
                <div className="space-y-3">
                  {(wirevizQ.data ?? []).map((diag) => (
                    <div key={diag.stem} className="space-y-2">
                      <div className="text-sm font-bold text-stone-900">{diag.title}</div>
                      {diag.svg_url ? (
                        <div className="overflow-x-auto rounded-lg border border-stone-200 bg-white p-2">
                          <img src={diag.svg_url} alt={diag.title} className="max-w-full" />
                        </div>
                      ) : (
                        <p className="text-xs text-red-600">{diag.error || "SVG недоступен"}</p>
                      )}
                      {diag.bom_rows.length > 0 && (
                        <div className="overflow-x-auto rounded-lg border border-stone-200">
                          <table className="w-full text-left text-xs">
                            <thead className="bg-stone-100">
                              <tr>
                                {Object.keys(diag.bom_rows[0]).map((k) => (
                                  <th key={k} className="px-2 py-1.5">
                                    {k}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {diag.bom_rows.map((r, ri) => (
                                <tr key={ri} className="border-t border-stone-100">
                                  {Object.values(r).map((v, ci) => (
                                    <td key={ci} className="px-2 py-1">
                                      {v}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {previewTab === "bom" && (
                <div className="space-y-2">
                  {bomPreviewQ.data && bomPreviewQ.data.sheets.length > 0 ? (
                    <>
                      <div className="flex flex-wrap gap-1.5">
                        {bomPreviewQ.data.sheets.map((sh, i) => (
                          <Button
                            key={sh.name}
                            size="sm"
                            variant={bomSheetIdx === i ? "default" : "outline"}
                            onClick={() => setBomSheetIdx(i)}
                          >
                            {sh.name} ({sh.row_count})
                          </Button>
                        ))}
                      </div>
                      <div className="max-h-[460px] overflow-auto rounded-lg border border-stone-200">
                        <table className="w-full text-left text-xs">
                          <thead className="sticky top-0 bg-slate-900 text-white">
                            <tr>
                              {(bomPreviewQ.data.sheets[bomSheetIdx]?.headers ?? []).map((h, hi) => (
                                <th key={hi} className="whitespace-nowrap px-2.5 py-2">
                                  {h}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {(bomPreviewQ.data.sheets[bomSheetIdx]?.rows ?? []).map((row, ri) => (
                              <tr key={ri} className="border-t border-stone-100">
                                {row.map((cell, ci) => (
                                  <td
                                    key={ci}
                                    className={`px-2.5 py-1.5 ${cell.has_formula ? "bg-emerald-50 font-semibold text-emerald-900" : ""}`}
                                  >
                                    {cell.display}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  ) : (
                    <div className="text-xs text-stone-500">
                      {bomPreviewQ.data?.error || "Нет файла 04_BOM_Spec.xlsx для предпросмотра."}
                    </div>
                  )}
                </div>
              )}
            </Card>

            <div className="flex justify-between">
              <Button variant="outline" onClick={() => setStep(2)}>
                ← Назад
              </Button>
              <Button onClick={() => setStep(4)}>
                Далее: Ревизии, Светофор и Выпуск
                <ArrowRight className="size-4" />
              </Button>
            </div>
          </div>
        )}

        {/* STEP 4: Revisions Diff, Traffic Light & RFC */}
        {step === 4 && (
          <div className="space-y-4">
            <Card className="p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <GitCompare className="size-5 text-slate-800" />
                  <div>
                    <h2 className="text-base font-bold text-stone-900">
                      Сравнение ревизий ({selectedPkg}): {revDiffQ.data?.previous_version || "—"} →{" "}
                      {revDiffQ.data?.current_version || "—"}
                    </h2>
                    <p className="text-xs text-stone-500">
                      Поддержка визуального сравнения pdf2takeoff (красный/синий)
                    </p>
                  </div>
                </div>
                <Link to="/documents">
                  <Button size="sm">
                    <Layers className="size-3.5" />
                    Светофор и Sign-Off
                  </Button>
                </Link>
              </div>

              {revDiffQ.data?.pdf2takeoff_cli_hint && (
                <div className="overflow-x-auto rounded-lg bg-slate-900 px-3 py-2 font-mono text-[11px] text-emerald-300">
                  {revDiffQ.data.pdf2takeoff_cli_hint}
                </div>
              )}

              <div className="space-y-2">
                {(revDiffQ.data?.files ?? []).map((fd) => (
                  <div key={fd.slot} className="rounded-lg border border-stone-200 bg-stone-50 p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                      <span>{fd.current_file}</span>
                      <span className="text-stone-500">
                        Стр.: {fd.previous_pages ?? "—"} → {fd.current_pages}
                      </span>
                    </div>
                    {fd.added_lines.length > 0 && (
                      <div className="mt-1.5 space-y-0.5 text-[11px] text-emerald-800">
                        {fd.added_lines.slice(0, 4).map((l, i) => (
                          <div key={i} className="truncate">
                            + {l}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Card>

            <Card className="p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-bold text-stone-900">
                  Последние замечания (включая голосовые с объекта)
                </h2>
                <Link to="/issues">
                  <Button size="sm" variant="outline">
                    Все замечания
                  </Button>
                </Link>
              </div>
              <div className="space-y-2">
                {(rfcsQ.data ?? []).slice(0, 5).map((r) => (
                  <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-stone-200 p-2.5 text-xs">
                    <div>
                      <div className="font-semibold text-stone-900">{r.title}</div>
                      <div className="text-stone-500">
                        {r.author} · {r.affected_domains.map((d) => d.split("_")[0]).join(", ")}
                      </div>
                    </div>
                    <Badge variant={r.red_zone ? "red" : r.status === "approved" ? "green" : "amber"}>
                      {r.status}
                    </Badge>
                  </div>
                ))}
                {(rfcsQ.data ?? []).length === 0 && (
                  <p className="text-xs text-stone-500">RFC пока нет — создайте через чат ИИ-ГИПа или webhook.</p>
                )}
              </div>
            </Card>

            <div className="flex justify-start">
              <Button variant="outline" onClick={() => setStep(3)}>
                ← Назад к чертежам
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* Right Persistent AI Copilot Column */}
      <div className="hidden xl:block">
        <div className="sticky top-20 h-[calc(100vh-104px)]">
          <AiCopilotPanel onJobQueued={handleJobQueued} onDataChanged={refreshWorkspace} />
        </div>
      </div>
      <BaseGeometryConfirmDialog
        open={pendingBaseAction !== null}
        actionLabel={
          pendingBaseAction?.kind === "lidar"
            ? "Принять LiDAR-замер в eh_table.csv и пересобрать проект"
            : "Полная пересборка Старого дома EH (IFC + 3D + все пакеты)"
        }
        loading={lidarApplyMut.isPending || rebuildMut.isPending}
        onCancel={() => setPendingBaseAction(null)}
        onConfirm={() => {
          if (pendingBaseAction?.kind === "lidar") lidarApplyMut.mutate(pendingBaseAction.scanId);
          else if (pendingBaseAction?.kind === "rebuild") rebuildMut.mutate("all_eh");
        }}
      />
    </div>
  );
}
