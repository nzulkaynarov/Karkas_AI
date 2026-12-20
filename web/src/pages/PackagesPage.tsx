import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type ColumnDef,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table";
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  Download,
  FileCheck2,
  FileUp,
  QrCode,
  ShieldCheck,
  Stamp,
} from "lucide-react";
import * as React from "react";
import { Link, useSearchParams } from "react-router-dom";

import {
  Badge,
  Button,
  Card,
  Dialog,
  Input,
  Sheet,
  formatBytes,
} from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import type { BomVerifyResponse, PackageFileItem, PackageSummary } from "@/types/api";

function TrafficBadge({ pkg }: { pkg: PackageSummary }) {
  if (pkg.traffic_light === "green") return <Badge variant="green">{pkg.status_label}</Badge>;
  if (pkg.traffic_light === "amber") return <Badge variant="amber">{pkg.status_label}</Badge>;
  if (pkg.traffic_light === "red") return <Badge variant="red">{pkg.status_label}</Badge>;
  return <Badge variant="neutral">{pkg.status_label}</Badge>;
}

export function PackagesPage() {
  const qc = useQueryClient();
  const { user } = useAuth();
  // With auth enabled the server records the logged-in ГИП as approver (no free-text identity).
  const identityFromLogin = Boolean(user?.auth_enabled);
  const canApprove = hasRole(user, "gip");
  const packagesQ = useQuery({ queryKey: ["packages"], queryFn: api.listPackages });

  const [searchParams] = useSearchParams();
  const pkgParam = searchParams.get("pkg");
  const [selectedPkgId, setSelectedPkgId] = React.useState<string>(pkgParam ?? "PKG_01_Electrical");
  const [sheetOpen, setSheetOpen] = React.useState(Boolean(pkgParam));
  const [approveDialogOpen, setApproveDialogOpen] = React.useState(false);
  const [bomResult, setBomResult] = React.useState<BomVerifyResponse | null>(null);
  const [draftVersion, setDraftVersion] = React.useState("v1.0");
  const [approverName, setApproverName] = React.useState("");
  const [approverRole, setApproverRole] = React.useState("ГИП / Архитектор");
  const [approveComment, setApproveComment] = React.useState("");
  const [confirmed, setConfirmed] = React.useState(false);
  const [feedback, setFeedback] = React.useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [sorting, setSorting] = React.useState<SortingState>([]);
  const [globalFilter, setGlobalFilter] = React.useState("");

  const packages = packagesQ.data ?? [];
  const activePkg = packages.find((p) => p.pkg === selectedPkgId) ?? packages[0] ?? null;

  const uploadFileM = useMutation({
    mutationFn: ({ pkg, file }: { pkg: string; file: File }) => api.uploadPackageFile(pkg, file),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["packages"] });
      setFeedback({ type: "ok", text: "Файл добавлен в пакет." });
    },
    onError: (err: Error) => setFeedback({ type: "err", text: err.message }),
  });

  const verifyBomM = useMutation({
    mutationFn: (pkg: string) => api.verifyBom(pkg),
    onSuccess: (res) => {
      setBomResult(res);
      setFeedback({
        type: res.ok ? "ok" : "err",
        text: res.ok
          ? `BOM проверен: формул SUM=${res.sum_formula_count}, ошибок нет.`
          : `Ошибки в BOM (${res.errors.length}).`,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", text: err.message }),
  });

  const buildM = useMutation({
    mutationFn: ({ pkg, version }: { pkg: string; version: string }) =>
      api.buildPackage(pkg, version),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["packages"] });
      setFeedback({
        type: "ok",
        text: `Собран черновик ${res.pkg} (${res.current_version}) со штампом ЧЕРНОВИК и QR-кодом.`,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", text: err.message }),
  });

  const approveM = useMutation({
    mutationFn: (pkg: string) =>
      api.approvePackage(pkg, {
        version: draftVersion,
        approver_name: approverName,
        approver_role: approverRole,
        comment: approveComment,
        confirmed,
      }),
    onSuccess: (res) => {
      setApproveDialogOpen(false);
      setConfirmed(false);
      void qc.invalidateQueries({ queryKey: ["packages"] });
      setFeedback({
        type: "ok",
        text: `Пакет ${res.pkg} (${res.approved_version}) УТВЕРЖДЁН! Предыдущая версия перенесена в 99_ARCHIVE.`,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", text: err.message }),
  });

  const columns = React.useMemo<ColumnDef<PackageFileItem>[]>(
    () => [
      {
        accessorKey: "name",
        header: "Файл документа",
        cell: (info) => (
          <span className="font-medium text-stone-900">{String(info.getValue())}</span>
        ),
      },
      {
        accessorKey: "extension",
        header: "Формат",
        cell: (info) => (
          <Badge variant="neutral">{String(info.getValue()).toUpperCase()}</Badge>
        ),
      },
      {
        accessorKey: "size_bytes",
        header: "Размер",
        cell: (info) => formatBytes(Number(info.getValue())),
      },
      {
        id: "actions",
        header: "",
        cell: ({ row }) => (
          <div className="flex justify-end">
            <a
              href={row.original.download_url}
              download
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-stone-200 px-3 text-xs font-medium text-stone-800 hover:bg-stone-100"
            >
              <Download className="size-3.5" />
              Скачать
            </a>
          </div>
        ),
      },
    ],
    [],
  );

  const table = useReactTable({
    data: activePkg?.files ?? [],
    columns,
    state: { sorting, globalFilter },
    onSortingChange: setSorting,
    onGlobalFilterChange: setGlobalFilter,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
  });

  return (
    <div className="space-y-6">
      {feedback && (
        <div
          className={`flex items-center justify-between rounded-xl border px-4 py-3 text-sm ${
            feedback.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-red-200 bg-red-50 text-red-900"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="text-xs font-semibold underline"
          >
            Скрыть
          </button>
        </div>
      )}

      {/* KPI Traffic Light Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {packages.map((pkg) => {
          const isSelected = activePkg?.pkg === pkg.pkg;
          return (
            <Card
              key={pkg.pkg}
              onClick={() => {
                setSelectedPkgId(pkg.pkg);
                setBomResult(null);
              }}
              className={`cursor-pointer p-5 transition-all ${
                isSelected ? "ring-2 ring-slate-900" : "hover:border-stone-300"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-stone-500">
                    {pkg.pkg}
                  </div>
                  <h3 className="mt-1 text-base font-semibold text-stone-900">{pkg.title}</h3>
                </div>
                {pkg.recommended_first && <Badge variant="blue">Старт MVP</Badge>}
              </div>

              <div className="mt-4 flex items-center justify-between">
                <TrafficBadge pkg={pkg} />
                <span className="text-xs font-semibold text-stone-600">
                  Комплектность: {pkg.completeness_pct}%
                </span>
              </div>

              <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-stone-100">
                <div
                  className={`h-full transition-all ${
                    pkg.traffic_light === "green" ? "bg-emerald-600" : "bg-amber-500"
                  }`}
                  style={{ width: `${pkg.completeness_pct}%` }}
                />
              </div>
            </Card>
          );
        })}
      </div>

      {/* Selected Package Detail Table + Inspector Trigger */}
      {activePkg && (
        <Card className="p-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-xl font-semibold text-stone-900">
                  {activePkg.pkg} — {activePkg.title}
                </h2>
                <TrafficBadge pkg={activePkg} />
              </div>
              <p className="mt-1 text-sm text-stone-600">
                Стандарт комплекта подрядчику: 4 обязательных файла (ТЗ/RFQ, Чертежи + QR, Схемы,
                BOM).
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-2 rounded-lg border border-stone-300 bg-white px-4 text-sm font-medium text-stone-900 hover:bg-stone-50">
                <FileUp className="size-4" />
                Добавить файл в пакет
                <input
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    const fl = e.target.files;
                    if (!fl) return;
                    Array.from(fl).forEach((file) =>
                      uploadFileM.mutate({ pkg: activePkg.pkg, file }),
                    );
                    e.target.value = "";
                  }}
                />
              </label>

              <Button
                variant="outline"
                onClick={() => {
                  setDraftVersion(activePkg.current_version ?? "v1.0");
                  setSheetOpen(true);
                }}
              >
                <QrCode className="size-4" />
                Инспектор, BOM и QR
              </Button>

              <Button
                variant="success"
                disabled={
                  !canApprove || activePkg.files.filter((f) => f.extension === ".pdf").length === 0
                }
                title={canApprove ? undefined : "Утверждение доступно только роли ГИП"}
                onClick={() => {
                  setDraftVersion(activePkg.current_version ?? "v1.0");
                  setConfirmed(false);
                  setApproveDialogOpen(true);
                }}
              >
                <ShieldCheck className="size-4" />
                Утвердить (Sign-Off)
              </Button>
            </div>
          </div>

          {/* 4 Mandatory Slots */}
          <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {activePkg.mandatory_slots.map((slot) => (
              <div
                key={slot.slot}
                className={`rounded-lg border p-3 text-xs ${
                  slot.present
                    ? "border-emerald-200 bg-emerald-50/70 text-emerald-900"
                    : "border-stone-200 bg-stone-50 text-stone-600"
                }`}
              >
                <div className="flex items-center gap-1.5 font-semibold">
                  <CheckCircle2
                    className={`size-4 ${slot.present ? "text-emerald-600" : "text-stone-400"}`}
                  />
                  <span>{slot.slot}</span>
                </div>
                <div className="mt-1 truncate">{slot.label}</div>
              </div>
            ))}
          </div>

          {/* TanStack Table */}
          <div className="mt-6 space-y-3">
            <div className="flex items-center justify-between gap-4">
              <Input
                placeholder="Поиск по файлам пакета..."
                value={globalFilter}
                onChange={(e) => setGlobalFilter(e.target.value)}
                className="max-w-xs"
              />
              {activePkg.latest_signoff && (
                <div className="text-xs text-stone-600">
                  Последнее утверждение:{" "}
                  <strong>
                    {activePkg.latest_signoff.approver_name} ({activePkg.latest_signoff.version})
                  </strong>
                </div>
              )}
            </div>

            <div className="overflow-x-auto rounded-lg border border-stone-200">
              <table className="w-full text-left text-sm">
                <thead className="bg-stone-50 text-xs uppercase text-stone-600">
                  {table.getHeaderGroups().map((hg) => (
                    <tr key={hg.id}>
                      {hg.headers.map((header) => (
                        <th key={header.id} className="px-4 py-3 font-semibold">
                          {header.isPlaceholder
                            ? null
                            : flexRender(header.column.columnDef.header, header.getContext())}
                        </th>
                      ))}
                    </tr>
                  ))}
                </thead>
                <tbody className="divide-y divide-stone-200">
                  {table.getRowModel().rows.length > 0 ? (
                    table.getRowModel().rows.map((row) => (
                      <tr key={row.id} className="hover:bg-stone-50">
                        {row.getVisibleCells().map((cell) => (
                          <td key={cell.id} className="px-4 py-3">
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </td>
                        ))}
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={columns.length} className="px-4 py-8 text-center text-stone-500">
                        В папке <code>03_DELIVERABLES/{activePkg.pkg}/</code> пока нет файлов.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </Card>
      )}

      {/* Sheet Drawer: BOM Verification, Draft Stamp & QR Code */}
      <Sheet
        open={sheetOpen && activePkg !== null}
        onClose={() => setSheetOpen(false)}
        title={activePkg ? `Инспектор пакета ${activePkg.pkg}` : ""}
        subtitle="Проверка BOM-сметы, выпуск черновика с QR-кодом и история архива 99_ARCHIVE"
      >
        {activePkg && (
          <div className="space-y-6">
            <div className="rounded-xl border border-stone-200 p-4">
              <h3 className="text-sm font-semibold text-stone-900">1. Проверка ведомости BOM</h3>
              <p className="mt-1 text-xs text-stone-600">
                Запускает <code>scripts/verify_bom.py</code>: проверяет ошибки формул, наличие живых{" "}
                <code>SUM()</code> и отрицательные количества.
              </p>
              <div className="mt-3">
                <Button
                  variant="outline"
                  loading={verifyBomM.isPending}
                  onClick={() => verifyBomM.mutate(activePkg.pkg)}
                >
                  <FileCheck2 className="size-4" />
                  Проверить 04_BOM_Spec.xlsx
                </Button>
              </div>
              {bomResult && (
                <div
                  className={`mt-3 rounded-lg border p-3 text-xs ${
                    bomResult.ok
                      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                      : "border-red-200 bg-red-50 text-red-900"
                  }`}
                >
                  <div className="font-semibold">
                    {bomResult.ok ? "BOM валиден" : "Обнаружены ошибки в BOM"} ({bomResult.file})
                  </div>
                  <div>Листы: {bomResult.checked_sheets.join(", ") || "—"}</div>
                  <div>Формул SUM: {bomResult.sum_formula_count}</div>
                  {bomResult.errors.length > 0 && (
                    <ul className="mt-1 list-disc pl-4">
                      {bomResult.errors.map((err) => (
                        <li key={err}>{err}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-stone-200 p-4">
              <h3 className="text-sm font-semibold text-stone-900">
                2. Сборка PDF с QR-кодом и штампом ЧЕРНОВИК
              </h3>
              {activePkg.files.filter((f) => f.extension === ".pdf").length === 0 ? (
                <p className="mt-2 rounded-lg bg-stone-50 p-2.5 text-xs text-stone-600">
                  В пакете пока нет исходных PDF-файлов. Загрузите их выше или сформируйте
                  комплект в <code>03_DELIVERABLES/{activePkg.pkg}/</code>.
                </p>
              ) : (
                <div className="mt-3 flex items-center gap-3">
                  <Input
                    value={draftVersion}
                    onChange={(e) => setDraftVersion(e.target.value)}
                    placeholder="v1.0"
                    className="max-w-[140px]"
                  />
                  <Button
                    loading={buildM.isPending}
                    onClick={() => buildM.mutate({ pkg: activePkg.pkg, version: draftVersion })}
                  >
                    <Stamp className="size-4" />
                    Собрать ЧЕРНОВИК
                  </Button>
                </div>
              )}
            </div>

            {activePkg.qr_data_uri && activePkg.current_version && (
              <div className="rounded-xl border border-stone-200 p-4">
                <h3 className="text-sm font-semibold text-stone-900">
                  3. QR-код актуальности ({activePkg.current_version})
                </h3>
                <div className="mt-3 flex items-center gap-4">
                  <img
                    src={activePkg.qr_data_uri}
                    alt="QR статус"
                    className="size-28 rounded-lg border border-stone-200"
                  />
                  <div className="space-y-2 text-xs text-stone-600">
                    <div className="break-all font-mono">{activePkg.qr_status_url}</div>
                    <Link
                      to={`/status/${activePkg.pkg}/${activePkg.current_version}`}
                      className="inline-flex min-h-[36px] items-center rounded-lg bg-slate-900 px-3 font-medium text-white hover:bg-slate-800"
                    >
                      Открыть экран QR-проверки
                    </Link>
                  </div>
                </div>
              </div>
            )}

            <div className="rounded-xl border border-stone-200 p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
                <Archive className="size-4" />
                История архива (<code>99_ARCHIVE/{activePkg.pkg}/</code>)
              </div>
              {activePkg.archived_versions.length === 0 ? (
                <p className="mt-2 text-xs text-stone-500">Архивных выпусков пока нет.</p>
              ) : (
                <ul className="mt-2 space-y-1 text-xs text-stone-700">
                  {activePkg.archived_versions.map((ver) => (
                    <li key={ver} className="rounded bg-stone-50 px-2 py-1 font-mono">
                      {ver}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </Sheet>

      {/* Poka-Yoke Sign-Off Dialog */}
      <Dialog
        open={approveDialogOpen && activePkg !== null}
        onClose={() => setApproveDialogOpen(false)}
        title={`Утверждение пакета ${activePkg?.pkg ?? ""}`}
        description="Фиксация Sign-Off переведёт пакет в статус УТВЕРЖДЕНО (зелёный сигнал светофора)."
      >
        <div className="space-y-4">
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
            <div className="flex items-center gap-1.5 font-semibold">
              <AlertTriangle className="size-4" />
              Последствия операции (Poka-Yoke):
            </div>
            <ul className="mt-1 list-disc pl-5 space-y-0.5">
              <li>С чертежей будет снят водяной знак «ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА».</li>
              <li>Предыдущие файлы перенесутся в <code>99_ARCHIVE/</code>.</li>
              <li>QR-код на старых распечатках начнёт показывать красный экран «УСТАРЕЛО».</li>
            </ul>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">Версия *</label>
              <Input value={draftVersion} onChange={(e) => setDraftVersion(e.target.value)} />
            </div>
            {identityFromLogin ? (
              <div className="sm:col-span-2 rounded-lg border border-stone-200 bg-stone-50 p-3 text-xs text-stone-700">
                Утверждает: <strong>{user?.name}</strong> ({user?.role_label}) — личность берётся
                из входа в систему и записывается в журнал Sign-Off.
              </div>
            ) : (
              <>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-stone-700">Роль *</label>
                  <select
                    value={approverRole}
                    onChange={(e) => setApproverRole(e.target.value)}
                    className="w-full min-h-[40px] rounded-lg border border-stone-300 bg-white px-3 text-sm"
                  >
                    <option value="ГИП / Архитектор">ГИП / Архитектор</option>
                    <option value="Руководитель проекта (PM)">Руководитель проекта (PM)</option>
                    <option value="Заказчик">Заказчик</option>
                    <option value="Инженер-электрик">Инженер-электрик</option>
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-xs font-semibold text-stone-700">
                    ФИО утверждающего *
                  </label>
                  <Input
                    value={approverName}
                    onChange={(e) => setApproverName(e.target.value)}
                    placeholder="Например: Умарбек"
                  />
                </div>
              </>
            )}
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-semibold text-stone-700">
                Комментарий к выпуску
              </label>
              <Input
                value={approveComment}
                onChange={(e) => setApproveComment(e.target.value)}
                placeholder="Проверено, разрешено к монтажу/закупке"
              />
            </div>
          </div>

          <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-stone-200 p-3 text-xs text-stone-800">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
              className="mt-0.5 size-4"
            />
            <span>
              Я проверил чертежи, схемы и ведомость BOM и подтверждаю перевод версии{" "}
              <strong>{draftVersion}</strong> в статус <strong>УТВЕРЖДЕНО</strong>.
            </span>
          </label>

          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setApproveDialogOpen(false)}>
              Вернуться и проверить
            </Button>
            <Button
              variant="success"
              disabled={!confirmed || (!identityFromLogin && approverName.trim().length < 2)}
              loading={approveM.isPending}
              onClick={() => activePkg && approveM.mutate(activePkg.pkg)}
            >
              Да, утвердить версию
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
