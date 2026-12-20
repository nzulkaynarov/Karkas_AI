/**
 * Work on the master Pascal project beside its viewer: photos (Blender, on the server) and
 * the takeoff by trade. Both read the scene on the server, so they always match the model.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Download, ListChecks } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import type { FurnishPhoto } from "@/types/api";

const QUALITY_LABEL: Record<FurnishPhoto["quality"], string> = {
  fast: "Быстро (секунды)",
  high: "Качественно (несколько минут)",
};

export function PascalWorkPanel() {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <PhotoSection />
      <TakeoffSection />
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
    <section className="space-y-3 rounded-xl border border-stone-200 p-4" aria-label="Фото модели">
      <h3 className="flex items-center gap-2 font-semibold text-stone-900">
        <Camera className="size-4" aria-hidden="true" />
        Фото модели
      </h3>
      <p className="text-sm text-stone-600">
        Реалистичный снимок текущей модели Pascal. Сервер выгружает модель и рендерит её в Blender.
        Это черновик D05.
      </p>
      {viewsQ.isError && <p className="text-sm text-red-700">Модель Pascal сейчас недоступна.</p>}
      {canRequest && viewsQ.data && viewsQ.data.length > 0 && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-sm">
            <span className="text-stone-600">Вид</span>
            <select
              className="h-9 rounded-md border border-stone-300 bg-white px-2 focus-visible:outline-none focus-visible:ring-2"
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
          <label className="grid gap-1 text-sm">
            <span className="text-stone-600">Качество</span>
            <select
              className="h-9 rounded-md border border-stone-300 bg-white px-2 focus-visible:outline-none focus-visible:ring-2"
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
      {request.isError && <p className="text-sm text-red-700">{(request.error as Error).message}</p>}
      {job && (
        <p className="text-sm text-stone-600" role="status">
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
                  className="aspect-video w-full rounded-md border border-stone-200 object-cover"
                  loading="lazy"
                />
              </a>
              <span className="mt-1 block truncate text-xs text-stone-500" title={p.variant}>
                {p.variant}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-stone-500">Фото ещё не делали.</p>
      )}
    </section>
  );
}

function TakeoffSection() {
  const takeoffQ = useQuery({ queryKey: ["pascal-takeoff"], queryFn: () => api.pascalTakeoff() });
  const takeoff = takeoffQ.data;
  return (
    <section className="space-y-3 rounded-xl border border-stone-200 p-4" aria-label="Ведомость по модели">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="flex items-center gap-2 font-semibold text-stone-900">
          <ListChecks className="size-4" aria-hidden="true" />
          Ведомость по модели
        </h3>
        <Button size="sm" variant="outline" onClick={() => void takeoffQ.refetch()} loading={takeoffQ.isFetching}>
          Пересчитать
        </Button>
      </div>
      <p className="text-sm text-stone-600">
        Инженерия и предметы, которые ГИП расставил в Pascal, по разделам. Считается на сервере из текущей модели.
      </p>
      {takeoffQ.isError && <p className="text-sm text-red-700">Модель Pascal сейчас недоступна.</p>}
      {takeoff && takeoff.rows.length === 0 && (
        <p className="text-sm text-stone-500">
          В модели пока нет инженерии и предметов, поэтому ведомость пуста.
        </p>
      )}
      {takeoff && takeoff.rows.length > 0 && (
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-left text-stone-500">
              <th className="py-1 font-normal">Раздел</th>
              <th className="py-1 font-normal">Наименование</th>
              <th className="py-1 text-right font-normal">Кол-во</th>
            </tr>
          </thead>
          <tbody>
            {takeoff.rows.map((row) => (
              <tr key={`${row.trade}|${row.name}|${row.spec}`} className="border-t border-stone-200 align-top">
                <td className="py-1 text-stone-500">{row.trade_label}</td>
                <td className="py-1">
                  {row.name}
                  {row.spec && <span className="block text-stone-500">{row.spec}</span>}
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
          <a className="inline-flex items-center gap-1 text-sm underline" href="/api/pascal/takeoff.xlsx">
            <Download className="size-4" aria-hidden="true" />
            Скачать ведомость (Excel, черновик)
          </a>
          {takeoff.assumptions.map((a) => (
            <p key={a} className="text-xs text-stone-500">
              {a}
            </p>
          ))}
        </>
      )}
    </section>
  );
}
