/**
 * Work on the master Pascal project beside its viewer: photos (Blender, on the server), the
 * takeoff by trade and own 3D models. All read the scene on the server, so they match the model.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Download, ListChecks, Trash2, Upload } from "lucide-react";
import { useState } from "react";

import { Button, Dialog, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import type { FurnishPhoto, PascalModel } from "@/types/api";

const QUALITY_LABEL: Record<FurnishPhoto["quality"], string> = {
  fast: "Быстро (секунды)",
  high: "Качественно (несколько минут)",
};

export function PascalWorkPanel() {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <PhotoSection />
      <TakeoffSection />
      <div className="lg:col-span-2">
        <OwnModelsSection />
      </div>
    </div>
  );
}

function PhotoSection() {
  const { user } = useAuth();
  const canRequest = hasRole(user, "foreman");
  const queryClient = useQueryClient();
  const viewsQ = useQuery({ queryKey: ["pascal-views"], queryFn: () => api.pascalViews() });
  const [view, setView] = useState("");
  const [quality, setQuality] = useState<FurnishPhoto["quality"]>("fast");
  const [jobId, setJobId] = useState<string | null>(null);
  const jobQ = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.getJob(jobId as string),
    enabled: jobId !== null,
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      return status === "succeeded" || status === "failed" ? false : 2000;
    },
  });
  const job = jobQ.data;
  const running = jobId !== null && job?.status !== "succeeded" && job?.status !== "failed";
  const photosQ = useQuery({
    queryKey: ["furnish-photos", job?.status],
    queryFn: () => api.furnishPhotos(),
  });
  const request = useMutation({
    mutationFn: () => api.requestPascalPhoto(view || (viewsQ.data?.[0]?.id ?? ""), quality),
    onSuccess: (record) => {
      setJobId(record.id);
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
  const photos = (photosQ.data ?? []).filter((p) => p.status === "done").slice(0, 6);

  return (
    <section className="space-y-3 rounded-lg border border-line p-4" aria-label="Фото модели">
      <h3 className="flex items-center gap-2 font-semibold text-ink">
        <Camera className="size-4" aria-hidden="true" />
        Фото модели
      </h3>
      <p className="text-body-sm text-ink-2">
        Реалистичный снимок текущей модели Pascal. Сервер выгружает модель и рендерит её в Blender.
        Это черновик D05.
      </p>
      {viewsQ.isError && <p className="text-body-sm text-danger-ink">Модель Pascal сейчас недоступна.</p>}
      {canRequest && viewsQ.data && viewsQ.data.length > 0 && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-body-sm">
            <span className="text-ink-2">Вид</span>
            <select
              className="h-9 rounded-sm border border-line-strong bg-surface px-2 focus-visible:outline-none focus-visible:ring-2"
              value={view || viewsQ.data[0].id}
              onChange={(e) => setView(e.target.value)}
            >
              {viewsQ.data.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-body-sm">
            <span className="text-ink-2">Качество</span>
            <select
              className="h-9 rounded-sm border border-line-strong bg-surface px-2 focus-visible:outline-none focus-visible:ring-2"
              value={quality}
              onChange={(e) => setQuality(e.target.value as FurnishPhoto["quality"])}
            >
              {(Object.keys(QUALITY_LABEL) as FurnishPhoto["quality"][]).map((q) => (
                <option key={q} value={q}>
                  {QUALITY_LABEL[q]}
                </option>
              ))}
            </select>
          </label>
          <Button
            size="sm"
            onClick={() => request.mutate()}
            loading={request.isPending || running}
            disabled={request.isPending || running}
          >
            Сделать фото
          </Button>
        </div>
      )}
      {request.isError && <p className="text-body-sm text-danger-ink">{(request.error as Error).message}</p>}
      {job && (
        <p className="text-body-sm text-ink-2" role="status">
          {job.status === "failed"
            ? `Фото не получилось: ${job.error ?? "ошибка рендера"}`
            : job.status === "succeeded"
              ? "Фото готово."
              : `${job.step_message} · ${job.progress_pct}%`}
        </p>
      )}
      {photos.length > 0 ? (
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {photos.map((p) => (
            <li key={p.id}>
              <a href={`/api/furnish-photos/${p.id}/photo.png`} target="_blank" rel="noreferrer">
                <img
                  src={`/api/furnish-photos/${p.id}/photo.png`}
                  alt={`Фото: ${p.variant}`}
                  className="aspect-video w-full rounded-sm border border-line object-cover"
                  loading="lazy"
                />
              </a>
              <span className="mt-1 block truncate text-caption text-ink-3" title={p.variant}>
                {p.variant}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-body-sm text-ink-3">Фото ещё не делали.</p>
      )}
    </section>
  );
}

function TakeoffSection() {
  const takeoffQ = useQuery({ queryKey: ["pascal-takeoff"], queryFn: () => api.pascalTakeoff() });
  const takeoff = takeoffQ.data;
  return (
    <section className="space-y-3 rounded-lg border border-line p-4" aria-label="Ведомость по модели">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="flex items-center gap-2 font-semibold text-ink">
          <ListChecks className="size-4" aria-hidden="true" />
          Ведомость по модели
        </h3>
        <Button size="sm" variant="secondary" onClick={() => void takeoffQ.refetch()} loading={takeoffQ.isFetching}>
          Пересчитать
        </Button>
      </div>
      <p className="text-body-sm text-ink-2">
        Инженерия и предметы, которые ГИП расставил в Pascal, по разделам. Считается на сервере из текущей модели.
      </p>
      {takeoffQ.isError && <p className="text-body-sm text-danger-ink">Модель Pascal сейчас недоступна.</p>}
      {takeoff && takeoff.rows.length === 0 && (
        <p className="text-body-sm text-ink-3">
          В модели пока нет инженерии и предметов, поэтому ведомость пуста.
        </p>
      )}
      {takeoff && takeoff.rows.length > 0 && (
        <table className="w-full border-collapse text-body-sm">
          <thead>
            <tr className="text-left text-ink-3">
              <th className="py-1 font-normal">Раздел</th>
              <th className="py-1 font-normal">Наименование</th>
              <th className="py-1 text-right font-normal">Кол-во</th>
            </tr>
          </thead>
          <tbody>
            {takeoff.rows.map((row) => (
              <tr key={`${row.trade}|${row.name}|${row.spec}`} className="border-t border-line align-top">
                <td className="py-1 text-ink-3">{row.trade_label}</td>
                <td className="py-1">
                  {row.name}
                  {row.spec && <span className="block text-ink-3">{row.spec}</span>}
                </td>
                <td className="py-1 text-right tabular-nums">
                  {row.unit === "м" ? row.quantity.toFixed(2).replace(".", ",") : row.quantity} {row.unit}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {takeoff && (
        <>
          <a className="inline-flex items-center gap-1 text-body-sm underline" href="/api/pascal/takeoff.xlsx">
            <Download className="size-4" aria-hidden="true" />
            Скачать ведомость (Excel, черновик)
          </a>
          {takeoff.assumptions.map((a) => (
            <p key={a} className="text-caption text-ink-3">
              {a}
            </p>
          ))}
        </>
      )}
    </section>
  );
}

const UNIT_LABEL: Record<PascalModel["units"], string> = { m: "метры", cm: "сантиметры", mm: "миллиметры" };
const FORMATS = ".glb,.obj,.fbx,.stl,.ply";

const metres = (v: number) => v.toFixed(2).replace(".", ",");
const count = (v: number) => v.toLocaleString("ru-RU");

function modelState(m: PascalModel): { text: string; tone: string } {
  if (m.status === "failed") return { text: m.error ?? "Не получилось", tone: "text-danger-ink" };
  if (m.status !== "placed") return { text: "Готовится…", tone: "text-ink-3" };
  if (m.in_scene === false) return { text: "Удалена из модели в редакторе", tone: "text-attention-ink" };
  return { text: `В модели: ${m.placed_in ?? ""}`, tone: "text-ok-ink" };
}

function OwnModelsSection() {
  const { user } = useAuth();
  const canUpload = hasRole(user, "gip");
  const queryClient = useQueryClient();
  const placesQ = useQuery({ queryKey: ["pascal-places"], queryFn: () => api.pascalPlaces(), enabled: canUpload });
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [place, setPlace] = useState("");
  const [units, setUnits] = useState<PascalModel["units"]>("m");
  const [jobId, setJobId] = useState<string | null>(null);
  const [removing, setRemoving] = useState<PascalModel | null>(null);
  const jobQ = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.getJob(jobId as string),
    enabled: jobId !== null,
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      return status === "succeeded" || status === "failed" ? false : 2000;
    },
  });
  const job = jobQ.data;
  const running = jobId !== null && job?.status !== "succeeded" && job?.status !== "failed";
  const modelsQ = useQuery({ queryKey: ["pascal-models", job?.status], queryFn: () => api.pascalModels() });
  const upload = useMutation({
    mutationFn: () =>
      api.uploadPascalModel(file as File, place || (placesQ.data?.[0]?.id ?? ""), units, name),
    onSuccess: (model) => {
      setJobId(model.job_id);
      setFile(null);
      setName("");
      void queryClient.invalidateQueries({ queryKey: ["pascal-models"] });
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.deletePascalModel(id),
    onSuccess: () => {
      setRemoving(null);
      void queryClient.invalidateQueries({ queryKey: ["pascal-models"] });
      void queryClient.invalidateQueries({ queryKey: ["pascal-takeoff"] });
    },
  });
  const pickFile = (picked: File | null) => {
    setFile(picked);
    // GLB is in metres by its standard; STL files are usually drawn in millimetres
    if (picked) setUnits(picked.name.toLowerCase().endsWith(".stl") ? "mm" : "m");
  };
  const models = modelsQ.data ?? [];

  return (
    <section className="space-y-3 rounded-lg border border-line p-4" aria-label="Свои модели">
      <h3 className="flex items-center gap-2 font-semibold text-ink">
        <Upload className="size-4" aria-hidden="true" />
        Свои модели
      </h3>
      <p className="text-body-sm text-ink-2">
        Мебель, оборудование и другие предметы из своих файлов: GLB, OBJ, FBX, STL или PLY. Сервер упрощает
        модель, заменяет текстуры средним цветом и ставит её в центр выбранного помещения. Видят все, кто
        открывает 3D-модель. Передвинуть или повернуть её ГИП может в редакторе Pascal.
      </p>
      {canUpload && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (file) upload.mutate();
          }}
        >
          <label className="grid gap-1 text-body-sm">
            <span className="text-ink-2">Файл модели</span>
            <input
              type="file"
              accept={FORMATS}
              className="text-body-sm file:mr-2 file:rounded-sm file:border file:border-line-strong file:bg-surface file:px-2 file:py-1"
              onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
              key={jobId ?? "new"}
            />
          </label>
          <label className="grid gap-1 text-body-sm">
            <span className="text-ink-2">Название</span>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Как в файле"
              className="h-9 min-h-0 w-48"
              maxLength={120}
            />
          </label>
          <label className="grid gap-1 text-body-sm">
            <span className="text-ink-2">Куда поставить</span>
            <select
              className="h-9 rounded-sm border border-line-strong bg-surface px-2 focus-visible:outline-none focus-visible:ring-2"
              value={place || (placesQ.data?.[0]?.id ?? "")}
              onChange={(e) => setPlace(e.target.value)}
            >
              {(placesQ.data ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-body-sm">
            <span className="text-ink-2">Размеры в файле</span>
            <select
              className="h-9 rounded-sm border border-line-strong bg-surface px-2 focus-visible:outline-none focus-visible:ring-2"
              value={units}
              onChange={(e) => setUnits(e.target.value as PascalModel["units"])}
            >
              {(Object.keys(UNIT_LABEL) as PascalModel["units"][]).map((u) => (
                <option key={u} value={u}>
                  {UNIT_LABEL[u]}
                </option>
              ))}
            </select>
          </label>
          <Button
            type="submit"
            size="sm"
            disabled={!file || !placesQ.data?.length || upload.isPending || running}
            loading={upload.isPending || running}
          >
            Загрузить
          </Button>
        </form>
      )}
      {upload.isError && <p className="text-body-sm text-danger-ink">{(upload.error as Error).message}</p>}
      {job && (
        <p className="text-body-sm text-ink-2" role="status">
          {job.status === "failed"
            ? `Модель не добавлена: ${job.error ?? "ошибка"}`
            : job.status === "succeeded"
              ? "Модель добавлена в 3D-модель."
              : `${job.step_message} · ${job.progress_pct}%`}
        </p>
      )}
      {models.length === 0 ? (
        <p className="text-body-sm text-ink-3">Своих моделей пока нет.</p>
      ) : (
        <ul className="divide-y divide-line text-body-sm">
          {models.map((m) => {
            const state = modelState(m);
            return (
              <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div className="min-w-0">
                  <p className="font-medium text-ink">{m.name}</p>
                  <p className={`text-caption ${state.tone}`}>{state.text}</p>
                  {m.size_m && m.triangles !== null && (
                    <p className="text-caption text-ink-3">
                      {m.size_m.map(metres).join(" × ")} м (ширина × высота × глубина) ·{" "}
                      {count(m.triangles)} треугольников
                      {m.triangles_in !== null && m.triangles_in > m.triangles && ` (было ${count(m.triangles_in)})`}
                      {" · "}
                      {m.uploaded_by}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {m.size_m && (
                    <a
                      className="inline-flex items-center gap-1 underline"
                      href={`/api/pascal/models/${m.id}/model.glb`}
                    >
                      <Download className="size-4" aria-hidden="true" />
                      GLB
                    </a>
                  )}
                  {canUpload && (
                    <Button size="sm" variant="quiet" onClick={() => setRemoving(m)} aria-label={`Удалить ${m.name}`}>
                      <Trash2 className="size-4" aria-hidden="true" />
                    </Button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <Dialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title={`Удалить «${removing?.name ?? ""}»?`}
        description="Модель уберётся из 3D-модели Pascal, её файл удалится с сервера."
      >
        {remove.isError && <p className="mb-2 text-body-sm text-danger-ink">{(remove.error as Error).message}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setRemoving(null)}>
            Отмена
          </Button>
          <Button
            variant="danger"
            loading={remove.isPending}
            onClick={() => removing && remove.mutate(removing.id)}
          >
            Удалить
          </Button>
        </div>
      </Dialog>
    </section>
  );
}
