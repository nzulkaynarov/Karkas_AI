import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Play, RefreshCw, Search, Upload } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";

import { AtComputer } from "@/components/AtComputer";
import { BaseGeometryConfirmDialog } from "@/components/BaseGeometryConfirmDialog";
import { PageHeader } from "@/components/layout";
import { VERIFIED_STATUSES } from "@/components/PlanView";
import {
  Badge,
  Card,
  Button,
  Dialog,
  FileRow,
  Field,
  Input,
  KeyFigure,
  Notice,
  OriginMark,
  Num,
  Panel,
  Select,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
  formatBytes,
} from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { roomLabel, roomNames } from "@/lib/rooms";
import { useIsPhone } from "@/lib/useIsPhone";
import type { IntakeCategory, IntakeFileItem, PassportField, RoomPlanPuzzleReport } from "@/types/api";

const TABS = [
  ["passport", "Паспорт"],
  ["measurements", "Обмеры"],
  ["photos", "Фото участка"],
  ["datasheets", "Паспорта оборудования"],
] as const;
type SourceTab = (typeof TABS)[number][0];

const CATEGORY_OF_TAB: Partial<Record<SourceTab, IntakeCategory>> = {
  measurements: "inputs_measurements",
  photos: "site_photos",
  datasheets: "equipment_datasheets",
};

/**
 * «Исходные»: everything the project is built from — the object's passport, measurements and
 * the imported house model, site photos, equipment datasheets. `?tab=` picks the tab, `?scan=`
 * opens an uploaded scan on «Обмеры».
 */
export function SourcePage() {
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab");
  const tab: SourceTab = TABS.some(([id]) => id === requested)
    ? (requested as SourceTab)
    : params.get("scan")
      ? "measurements"
      : "passport";
  const filesQ = useQuery({ queryKey: ["intakeFiles"], queryFn: api.listIntakeFiles });
  const count = (category: IntakeCategory | undefined) =>
    category ? (filesQ.data ?? []).filter((f) => f.category === category).length : 0;

  return (
    <>
      <PageHeader
        title="Исходные"
        sub="Паспорт объекта, обмеры и модель дома, фото участка, паспорта оборудования."
      />
      <Tabs
        value={tab}
        onValueChange={(value) =>
          setParams(
            (prev) => {
              const next = new URLSearchParams(prev);
              next.set("tab", value);
              next.delete("scan");
              return next;
            },
            { replace: true },
          )
        }
      >
        <TabsList aria-label="Исходные">
          {TABS.map(([id, label]) => {
            const n = count(CATEGORY_OF_TAB[id]);
            return (
              <TabsTrigger key={id} value={id}>
                {label}
                {n > 0 && <span className="text-ink-3">· {n}</span>}
              </TabsTrigger>
            );
          })}
        </TabsList>
        <TabsContent value="passport" className="pt-6">
          <PassportTab />
        </TabsContent>
        <TabsContent value="measurements" className="flex flex-col gap-6 pt-6">
          <ScanPanel scanId={params.get("scan")} />
          <OpeningsPanel />
          <HouseModelPanel files={filesQ.data ?? []} />
        </TabsContent>
        <TabsContent value="photos" className="pt-6">
          <FilesPanel
            title="Фото участка"
            category="site_photos"
            files={filesQ.data ?? []}
            empty="Фото участка ещё не загружены."
          />
        </TabsContent>
        <TabsContent value="datasheets" className="flex flex-col gap-6 pt-6">
          <DatasheetSearch />
          <FilesPanel
            title="Файлы паспортов"
            category="equipment_datasheets"
            files={filesQ.data ?? []}
            empty="Паспорта оборудования ещё не загружены."
          />
        </TabsContent>
      </Tabs>
    </>
  );
}

// ---------- passport ----------

const NUMBER = /^\d[\d\s]*([.,]\d+)?$/;

/** The passport's form values: a value and a note for every field, by the field's key. */
type PassportForm = Record<string, { value: string; note: string }>;

/** What the server will refuse, said under the field before the form is sent. */
function passportSchema(fields: PassportField[]) {
  return z.record(z.string(), z.object({ value: z.string(), note: z.string() })).superRefine((values, ctx) => {
    for (const field of fields) {
      const value = (values[field.key]?.value ?? "").trim();
      if (field.kind === "number" && value && !NUMBER.test(value)) {
        ctx.addIssue({
          code: "custom",
          path: [field.key, "value"],
          message: "Нужно число. Откуда оно — пишется в соседнем поле",
        });
      }
    }
  });
}

function PassportTab() {
  const qc = useQueryClient();
  const { user } = useAuth();
  const canEdit = hasRole(user, "gip");
  const passportQ = useQuery({ queryKey: ["passport"], queryFn: api.getPassport });
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const budgetQ = useQuery({ queryKey: ["budget"], queryFn: api.getBudget, retry: false });
  const fields = React.useMemo(
    () => (passportQ.data?.fields ?? []).filter((field) => field.kind !== "class"),
    [passportQ.data],
  );
  const schema = React.useMemo(() => passportSchema(fields), [fields]);
  const form = useForm<PassportForm>({ resolver: zodResolver(schema) });
  const { reset } = form;

  React.useEffect(() => {
    if (passportQ.data) {
      reset(Object.fromEntries(fields.map((f) => [f.key, { value: f.value, note: f.note }])));
    }
  }, [passportQ.data, fields, reset]);

  const saveM = useMutation({
    mutationFn: api.updatePassport,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["passport"] }),
  });

  const tbd = passportQ.data?.tbd_fields.length ?? 0;
  const openings = sectionQ.data?.opening_records ?? [];
  const verified = openings.filter((r) => VERIFIED_STATUSES.has(r.status)).length;
  const errors = form.formState.errors;
  const groups = React.useMemo(() => {
    const out: [string, PassportField[]][] = [];
    for (const field of fields) {
      const last = out[out.length - 1];
      if (last && last[0] === field.group) last[1].push(field);
      else out.push([field.group, [field]]);
    }
    return out;
  }, [fields]);
  const total = budgetQ.data?.grand_total_usd;
  const estimate = total ? `${Math.round(total).toLocaleString("ru-RU")} $, считает портал` : "";

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
      <Panel
        title="Паспорт объекта"
        meta={
          tbd > 0 ? (
            <Badge variant="attention">Не заполнено: {tbd}</Badge>
          ) : (
            <Badge variant="ok">Заполнен</Badge>
          )
        }
      >
        <form
          onSubmit={form.handleSubmit((values) => saveM.mutate(values))}
          className="flex flex-col gap-4"
        >
          {groups.map(([title, own]) => (
            <fieldset key={title} disabled={!canEdit} className="grid gap-4 md:grid-cols-2">
              <legend className="mb-3 text-label text-ink-2">{title}</legend>
              {own.map((field) => {
                const id = `passport-${field.key}`;
                const error = errors[field.key]?.value?.message;
                const label = field.unit ? `${field.label}, ${field.unit}` : field.label;
                const hint =
                  field.key === "budget_cap" && estimate
                    ? `${field.hint} Смета сейчас: ${estimate}.`
                    : field.hint || undefined;
                if (field.kind === "long") {
                  return (
                    <Field key={field.key} label={label} htmlFor={id} hint={hint} error={error} className="md:col-span-2">
                      <Textarea id={id} rows={4} {...form.register(`${field.key}.value`)} />
                    </Field>
                  );
                }
                if (field.kind === "number") {
                  return (
                    <Field key={field.key} label={label} htmlFor={id} hint={hint} error={error}>
                      <div className="flex gap-2">
                        <Input id={id} inputMode="decimal" className="w-32 shrink-0" {...form.register(`${field.key}.value`)} />
                        <Input
                          aria-label={`${field.label}: откуда значение`}
                          placeholder="Откуда: замер, расчёт, ваши слова"
                          {...form.register(`${field.key}.note`)}
                        />
                      </div>
                    </Field>
                  );
                }
                return (
                  <Field key={field.key} label={label} htmlFor={id} hint={hint} error={error}>
                    <Input id={id} {...form.register(`${field.key}.value`)} />
                  </Field>
                );
              })}
            </fieldset>
          ))}
          <ObjectClassCard />
          {saveM.isError && (
            <Notice tone="danger" title="Паспорт не сохранён">
              {saveM.error.message}
            </Notice>
          )}
          {canEdit && (
            <div className="flex flex-wrap items-center justify-end gap-3">
              {saveM.isSuccess && !form.formState.isDirty && (
                <span role="status" className="text-body-sm text-ok-ink">
                  Паспорт сохранён.
                </span>
              )}
              <Button type="submit" loading={saveM.isPending}>
                Сохранить паспорт
              </Button>
            </div>
          )}
        </form>
      </Panel>
      <Panel title="Обмеры">
        <KeyFigure
          label="Проёмов с проверенными размерами"
          value={openings.length ? `${verified} из ${openings.length}` : "—"}
          hint="Остальные размеры предварительные: из эскиза или модели."
        />
        <Button asChild variant="secondary" size="sm">
          <Link to="/source?tab=measurements">Открыть обмеры</Link>
        </Button>
      </Panel>
    </div>
  );
}

/** The class of object: proposed by calculation from the sizes, confirmed by who leads it. */
function ObjectClassCard() {
  const qc = useQueryClient();
  const classQ = useQuery({ queryKey: ["object-class"], queryFn: api.getObjectClass });
  const [choosing, setChoosing] = React.useState(false);
  const [other, setOther] = React.useState("");
  const phone = useIsPhone();
  const confirmM = useMutation({
    mutationFn: (key: string) => api.confirmObjectClass(key),
    onSuccess: (view) => {
      qc.setQueryData(["object-class"], view);
      setChoosing(false);
      void qc.invalidateQueries({ queryKey: ["object-stage"] });
    },
  });
  const view = classQ.data;
  if (!view) return null;
  const shown = view.confirmed_name || view.proposed_name;
  return (
    <Card className="flex flex-col gap-2 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-label text-ink">Класс объекта</span>
        <span className="flex-1" />
        {view.confirmed ? (
          <Badge variant="ok">Подтверждён</Badge>
        ) : view.proposed ? (
          <OriginMark kind="code">Предложил расчёт</OriginMark>
        ) : null}
      </div>
      <p className="text-body text-ink">{shown ? `${shown}: ${view.reason}` : view.reason}</p>
      <p className="text-body-sm text-ink-2">
        Класс задаёт шаблон: разделы, задания стадий, точки контроля. Выбирают один раз, на первой стадии.
      </p>
      {view.can_change && phone && (
        <AtComputer
          className="flex flex-col gap-3"
          what="Подтверждение класса"
          why="Класс задаёт разделы и задания стадий и выбирается один раз: решайте на большом экране."
        />
      )}
      {view.can_change && !phone && !choosing && (
        <div className="flex flex-wrap gap-3">
          {view.proposed && view.proposed !== view.confirmed && (
            <Button size="sm" loading={confirmM.isPending} onClick={() => confirmM.mutate(view.proposed!)}>
              Подтвердить класс
            </Button>
          )}
          <Button size="sm" variant="quiet" onClick={() => setChoosing(true)}>
            Выбрать другой
          </Button>
        </div>
      )}
      {choosing && !phone && (
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Класс" htmlFor="object-class" className="min-w-48 flex-1">
            <Select id="object-class" value={other} onChange={(e) => setOther(e.target.value)}>
              <option value="">Выберите</option>
              {view.options.map((o) => (
                <option key={o.key} value={o.key} disabled={!o.available}>
                  {o.available ? o.name : `${o.name} — шаблона пока нет`}
                </option>
              ))}
            </Select>
          </Field>
          <Button size="sm" disabled={!other} loading={confirmM.isPending} onClick={() => confirmM.mutate(other)}>
            Подтвердить
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setChoosing(false)}>
            Отмена
          </Button>
        </div>
      )}
      {confirmM.isError && (
        <Notice tone="danger" title="Класс не записан">
          {confirmM.error.message}
        </Notice>
      )}
    </Card>
  );
}

// ---------- measurements: LiDAR scans ----------

function ScanPanel({ scanId }: { scanId: string | null }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const canScan = hasRole(user, "foreman");
  const isGip = hasRole(user, "gip");
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const scansQ = useQuery({
    queryKey: ["lidar-scans"],
    queryFn: api.listLidarScans,
    enabled: Boolean(scanId),
  });
  const rooms = sectionQ.data?.rooms ?? [];
  const names = roomNames(sectionQ.data);
  const [room, setRoom] = React.useState<number | null>(null);
  const [uploaded, setUploaded] = React.useState<RoomPlanPuzzleReport | null>(null);
  const [confirmApply, setConfirmApply] = React.useState(false);
  const report = uploaded ?? scansQ.data?.find((s) => s.scan_id === scanId) ?? null;
  const roomNum = room ?? rooms[0]?.num ?? null;

  const uploadM = useMutation({
    mutationFn: (file: File) => api.uploadLidarScan(file, roomNum),
    onSuccess: setUploaded,
  });
  const demoM = useMutation({ mutationFn: api.loadDemoLidar, onSuccess: setUploaded });
  const dismissM = useMutation({
    mutationFn: (id: string) => api.dismissLidarScan(id),
    onSuccess: () => {
      setUploaded(null);
      void qc.invalidateQueries({ queryKey: ["lidar-scans"] });
    },
  });
  const applyM = useMutation({
    mutationFn: (id: string) => api.applyLidarScan(id, true),
    onSuccess: () => {
      setConfirmApply(false);
      void qc.invalidateQueries({ queryKey: ["jobs"] });
      void qc.invalidateQueries({ queryKey: ["lidar-scans"] });
    },
    onError: () => setConfirmApply(false),
  });
  const error = uploadM.error ?? demoM.error ?? applyM.error ?? dismissM.error;

  return (
    <Panel
      title="Скан помещения"
      meta={<span className="text-body-sm text-ink-2">Сканер iPhone</span>}
    >
      <p className="text-body-sm text-ink-2">
        Загрузите файл скана с телефона (.json, .usdz или .zip). Скан сравнится с моделью; размеры
        меняет ГИП, когда примет расхождение.
      </p>
      {canScan && (
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Помещение" htmlFor="scan-room" className="basis-60">
            <Select
              id="scan-room"
              value={roomNum ?? ""}
              onChange={(e) => setRoom(Number(e.target.value))}
            >
              {rooms.map((r) => (
                <option key={r.num} value={r.num}>
                  {roomLabel(r.num, names)}
                </option>
              ))}
            </Select>
          </Field>
          <Button asChild variant="secondary" loading={uploadM.isPending}>
            <label className="cursor-pointer">
              <Upload aria-hidden="true" />
              Загрузить скан
              <input
                type="file"
                accept=".json,.usdz,.zip"
                className="sr-only"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) uploadM.mutate(file);
                  e.target.value = "";
                }}
              />
            </label>
          </Button>
          <Button variant="quiet" loading={demoM.isPending} onClick={() => demoM.mutate()}>
            Показать пример скана
          </Button>
        </div>
      )}
      {error && (
        <Notice tone="danger" title="Не получилось">
          {error.message}
        </Notice>
      )}
      {applyM.isSuccess && (
        <Notice tone="ok" title="Замер принят">
          Модель и пакеты пересобираются; ход работы виден вверху страницы.
        </Notice>
      )}
      {report && (
        <div className="flex flex-col gap-4">
          <Notice tone="attention" title="Сравнение скана с моделью">
            {report.poka_yoke_notice}
          </Notice>
          <div className="overflow-x-auto">
            <Table>
              <THead>
                <TR>
                  <TH>Проём</TH>
                  <TH>В модели: ш × в / низ, мм</TH>
                  <TH>По скану: ш × в / низ, мм</TH>
                  <TH>Разница, мм</TH>
                  <TH>Надёжность</TH>
                </TR>
              </THead>
              <TBody>
                {report.matches.map((m) => (
                  <TR key={m.scan_id}>
                    <TD>
                      <Num>{m.matched_mark || SCAN_KIND[m.kind] || m.kind}</Num>
                    </TD>
                    <TD>
                      <Num>
                        {m.before_width_mm ?? "—"} × {m.before_height_mm ?? "—"} / {m.before_sill_mm ?? "—"}
                      </Num>
                    </TD>
                    <TD>
                      <Num>
                        {m.after_width_mm} × {m.after_height_mm} / {m.after_sill_mm}
                      </Num>
                    </TD>
                    <TD>
                      <Num>
                        {m.delta_width_mm ?? 0} / {m.delta_height_mm ?? 0} / {m.delta_sill_mm ?? 0}
                      </Num>
                    </TD>
                    <TD>
                      <Badge variant={m.confidence === "high" ? "ok" : "attention"}>
                        {m.confidence === "high" ? "высокая" : "проверить"}
                      </Badge>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
          {canScan && !report.applied_at && (
            <div className="flex flex-wrap gap-3">
              <Button loading={applyM.isPending} onClick={() => setConfirmApply(true)}>
                Принять замер и пересобрать проект
              </Button>
              {isGip && (
                <Button
                  variant="secondary"
                  loading={dismissM.isPending}
                  onClick={() => dismissM.mutate(report.scan_id)}
                >
                  Отклонить скан
                </Button>
              )}
            </div>
          )}
        </div>
      )}
      <BaseGeometryConfirmDialog
        open={confirmApply && report !== null}
        actionLabel="Принять замер в модель дома и пересобрать проект"
        loading={applyM.isPending}
        onCancel={() => setConfirmApply(false)}
        onConfirm={() => report && applyM.mutate(report.scan_id)}
      />
    </Panel>
  );
}

// ---------- measurements: openings and their sources ----------

function OpeningsPanel() {
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const records = sectionQ.data?.opening_records ?? [];
  const verified = records.filter((r) => VERIFIED_STATUSES.has(r.status)).length;
  return (
    <Panel
      title="Проёмы и откуда их размеры"
      meta={
        records.length > 0 && (
          <Badge variant={verified === records.length ? "ok" : "attention"}>
            Проверено {verified} из {records.length}
          </Badge>
        )
      }
    >
      {records.length === 0 ? (
        <p className="text-body-sm text-ink-2">Модель дома ещё не собрана.</p>
      ) : (
        <div className="overflow-x-auto">
          <Table>
            <THead>
              <TR>
                <TH>Марка</TH>
                <TH>Помещения</TH>
                <TH>Заполнение</TH>
                <TH className="text-right">Ш × В, мм</TH>
                <TH className="text-right">Низ, мм</TH>
                <TH>Откуда размер</TH>
              </TR>
            </THead>
            <TBody>
              {records.map((r) => (
                <TR key={r.record_id}>
                  <TD>
                    <Link
                      to={`/model?tab=plan&element=${encodeURIComponent(r.mark)}`}
                      className="font-mono text-data text-brand underline"
                      aria-label={`${r.mark} на плане`}
                    >
                      {r.mark}
                    </Link>
                  </TD>
                  <TD>{r.room_nums.map((n) => `пом. ${n}`).join(", ") || "—"}</TD>
                  <TD>{r.fill_kind}</TD>
                  <TD className="text-right">
                    <Num>
                      {Math.round(r.width_mm)} × {Math.round(r.height_mm)}
                    </Num>
                  </TD>
                  <TD className="text-right">
                    <Num>{Math.round(r.sill_mm)}</Num>
                  </TD>
                  <TD>
                    <Badge variant={VERIFIED_STATUSES.has(r.status) ? "ok" : "attention"}>{r.status}</Badge>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </div>
      )}
    </Panel>
  );
}

// ---------- measurements: the imported house model ----------

const VIEW_LABELS: [string, string][] = [
  ["plan_e1", "План дома"],
  ["cut_eh", "Срез на высоте 1,5 м"],
  ["iso", "Участок, изометрия"],
  ["top", "Сверху"],
  ["front", "Спереди"],
  ["side", "Сбоку"],
];

function HouseModelPanel({ files }: { files: IntakeFileItem[] }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const isGip = hasRole(user, "gip");
  const geometryQ = useQuery({ queryKey: ["geometry"], queryFn: api.getGeometry });
  const [overwrite, setOverwrite] = React.useState<string | null>(null);
  const importM = useMutation({
    mutationFn: ({ name, force }: { name: string; force: boolean }) => api.importGeometry(name, force),
    onSuccess: () => {
      setOverwrite(null);
      void qc.invalidateQueries({ queryKey: ["geometry"] });
    },
  });
  const geom = geometryQ.data;
  const cadFiles = files.filter((f) => f.category === "inputs_measurements");
  const bbox = geom?.report?.bbox_mm;

  return (
    <Panel
      title="Модель дома"
      meta={
        geom?.locked ? (
          <Badge variant="ok">Зафиксирована: меняется только через решение</Badge>
        ) : (
          <Badge variant="attention">Ещё не загружена</Badge>
        )
      }
      action={<UploadButton category="inputs_measurements" label="Загрузить файл модели или обмера" />}
    >
      {bbox && geom?.report && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <KeyFigure label="Длина участка, мм" value={bbox.x.toLocaleString("ru-RU")} />
          <KeyFigure label="Ширина участка, мм" value={bbox.y.toLocaleString("ru-RU")} />
          <KeyFigure label="Высшая точка от земли, мм" value={bbox.z.toLocaleString("ru-RU")} />
        </div>
      )}
      {(geom?.stale_artifacts?.length ?? 0) > 0 && (
        <Notice tone="attention" title="Устарело после изменения модели">
          {geom?.stale_artifacts?.join(", ")}. Обновится при следующей пересборке.
        </Notice>
      )}
      {/* The client gets no views here: they see those of a release on «Обзор». */}
      {geom?.imported && Object.keys(geom.views_urls).length > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {VIEW_LABELS.map(([key, label]) =>
            geom.views_urls[key] ? (
              <a
                key={key}
                href={geom.views_urls[key]}
                target="_blank"
                rel="noreferrer"
                className="overflow-hidden rounded-md border border-line bg-surface hover:border-line-strong"
              >
                <img src={geom.views_urls[key]} alt={label} className="aspect-video w-full object-cover" />
                <span className="block px-2 py-1 text-caption text-ink-2">{label}</span>
              </a>
            ) : null,
          )}
        </div>
      )}
      <div>
        {cadFiles.length === 0 && <p className="text-body-sm text-ink-2">Файлов модели и обмеров пока нет.</p>}
        {cadFiles.map((f) => (
          <FileRow
            key={f.name}
            name={f.name}
            meta={formatBytes(f.size_bytes)}
            href={f.download_url}
            right={
              isGip &&
              f.cad_importable && (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={importM.isPending}
                  onClick={() =>
                    geom?.locked ? setOverwrite(f.name) : importM.mutate({ name: f.name, force: false })
                  }
                >
                  <Play aria-hidden="true" />
                  Сделать моделью дома
                </Button>
              )
            }
          />
        ))}
      </div>
      {importM.isError && (
        <Notice tone="danger" title="Модель не загружена">
          {importM.error.message}
        </Notice>
      )}
      <Dialog
        open={overwrite !== null}
        onClose={() => setOverwrite(null)}
        title="Заменить модель дома?"
        description="Текущая модель зафиксирована. Её файлы уйдут в архив, новой моделью станет выбранный файл."
      >
        <div className="flex flex-col gap-4">
          <p className="text-body-sm text-ink-2">
            Файл: <strong>{overwrite}</strong>
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOverwrite(null)}>
              Отмена
            </Button>
            <Button
              variant="danger"
              loading={importM.isPending}
              onClick={() => overwrite && importM.mutate({ name: overwrite, force: true })}
            >
              <RefreshCw aria-hidden="true" />
              В архив и заменить
            </Button>
          </div>
        </div>
      </Dialog>
    </Panel>
  );
}

// ---------- files by category ----------

function UploadButton({ category, label }: { category: IntakeCategory; label: string }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const uploadM = useMutation({
    mutationFn: (file: File) => api.uploadIntakeFile(category, file),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["intakeFiles"] }),
  });
  if (!hasRole(user, "foreman")) return null;
  return (
    <span className="flex flex-col items-end gap-1">
      <Button asChild variant="secondary" size="sm" loading={uploadM.isPending}>
        <label className="cursor-pointer">
          <Upload aria-hidden="true" />
          {label}
          <input
            type="file"
            multiple
            className="sr-only"
            onChange={(e) => {
              Array.from(e.target.files ?? []).forEach((file) => uploadM.mutate(file));
              e.target.value = "";
            }}
          />
        </label>
      </Button>
      {uploadM.isError && (
        <span role="alert" className="text-body-sm text-danger-ink">
          {uploadM.error.message}
        </span>
      )}
    </span>
  );
}

function FilesPanel({
  title,
  category,
  files,
  empty,
}: {
  title: string;
  category: IntakeCategory;
  files: IntakeFileItem[];
  empty: string;
}) {
  const own = files.filter((f) => f.category === category);
  const images = own.filter((f) => /\.(png|jpe?g|webp|heic)$/i.test(f.name));
  const others = own.filter((f) => !images.includes(f));
  return (
    <Panel title={title} action={<UploadButton category={category} label="Загрузить" />}>
      {own.length === 0 && <p className="text-body-sm text-ink-2">{empty}</p>}
      {images.length > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {images.map((f) => (
            <a
              key={f.name}
              href={f.download_url}
              target="_blank"
              rel="noreferrer"
              className="overflow-hidden rounded-md border border-line hover:border-line-strong"
            >
              <img src={f.download_url} alt={f.name} className="aspect-square w-full object-cover" />
            </a>
          ))}
        </div>
      )}
      {others.length > 0 && (
        <div>
          {others.map((f) => (
            <FileRow
              key={f.name}
              name={f.name}
              meta={formatBytes(f.size_bytes)}
              href={f.download_url}
              right={
                <a href={f.download_url} download aria-label={`Скачать ${f.name}`} className="text-ink-2">
                  <Download className="size-5" aria-hidden="true" />
                </a>
              }
            />
          ))}
        </div>
      )}
    </Panel>
  );
}

// ---------- datasheets: search ----------

function DatasheetSearch() {
  const [query, setQuery] = React.useState("");
  const resultsQ = useQuery({
    queryKey: ["datasheets", query],
    queryFn: () => api.searchDatasheets(query),
  });
  return (
    <Panel title="Поиск по паспортам и фактам объекта">
      <Field label="Что найти" htmlFor="datasheet-query">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-5 -translate-y-1/2 text-ink-3" aria-hidden="true" />
          <Input
            id="datasheet-query"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Например: котёл, бойлер, щит"
            className="pl-10"
          />
        </div>
      </Field>
      <div className="grid gap-3 md:grid-cols-2">
        {(resultsQ.data?.results ?? []).slice(0, 6).map((item, idx) => (
          <div key={`${item.title}-${idx}`} className="rounded-md border border-line p-3">
            <div className="text-label text-ink">{item.title}</div>
            <p className="mt-1 line-clamp-2 text-body-sm text-ink-2">{item.snippet}</p>
          </div>
        ))}
      </div>
    </Panel>
  );
}

/** What the scanner calls an opening, in the portal's words. */
const SCAN_KIND: Record<string, string> = { window: "окно", door: "дверь", opening: "проём" };
