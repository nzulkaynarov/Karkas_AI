import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useEffect } from "react";

import { Button, Card, formatDay, formatUsd } from "@/components/ui";
import { api } from "@/lib/api";

const file = (name: string) => `/api/shown/file/${encodeURIComponent(name)}`;

/**
 * What the client sees of the object: the house of the latest release the ГИП admitted —
 * the views, the model to turn, the rooms, the estimate — and nothing of the work in
 * progress (work plan, step 7).
 */
export function ShownProject() {
  const shownQ = useQuery({ queryKey: ["shown"], queryFn: api.getShown });
  const shown = shownQ.data;
  const model = shown?.model;
  useEffect(() => {
    // three.js comes with the viewer: loaded only when there is a model to show
    if (model) void import("@google/model-viewer");
  }, [model]);
  if (!shown || shown.number === null) return null;
  const rooms = shown.rooms ?? [];
  const area = rooms.reduce((sum, r) => sum + r.area_m2, 0);
  const m2 = (n: number) => n.toLocaleString("ru-RU", { maximumFractionDigits: 1 });
  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3 p-6">
        <div>
          <h2 className="text-h2 text-ink">Проект на {shown.at ? formatDay(shown.at.slice(0, 10)) : ""}</h2>
          <p className="text-body-sm text-ink-2">Выпуск {shown.number}. Всё на этой странице — из него.</p>
        </div>
        <Button asChild>
          <a href="/api/shown/album" target="_blank" rel="noreferrer">
            <Download aria-hidden="true" />
            Альбом одним файлом
          </a>
        </Button>
      </div>
      {(shown.views ?? []).length > 0 && (
        <ul className="grid gap-4 px-6 pb-6 sm:grid-cols-2 lg:grid-cols-3">
          {(shown.views ?? []).map((view) => (
            <li key={view.name}>
              <a href={file(view.name)} target="_blank" rel="noreferrer">
                <img
                  src={file(view.name)}
                  alt={view.title || "Вид объекта"}
                  loading="lazy"
                  className="aspect-video w-full rounded-md border border-line object-cover"
                />
              </a>
              {view.title && <p className="mt-1 text-body-sm text-ink-2">{view.title}</p>}
            </li>
          ))}
        </ul>
      )}
      <div className="grid border-t border-line lg:grid-cols-2">
        {model && (
          <div className="p-6">
            <h3 className="text-h3 text-ink">Дом в объёме</h3>
            <p className="text-body-sm text-ink-2">Модель можно повернуть и приблизить прямо на странице.</p>
            <model-viewer
              src={file(model)}
              alt="Модель дома и участка"
              camera-controls
              shadow-intensity="0.6"
              className="mt-3 block aspect-video h-auto w-full rounded-md bg-sunken"
            />
          </div>
        )}
        <div className="border-t border-line p-6 lg:border-t-0 lg:border-l">
          <h3 className="text-h3 text-ink">Помещения</h3>
          <ul className="mt-1 space-y-1 text-body-sm text-ink">
            {rooms.map((room) => (
              <li key={room.number}>
                {room.number}. {room.name} — {m2(room.area_m2)} м²
              </li>
            ))}
          </ul>
          <p className="mt-2 text-body-sm text-ink-2">
            Всего помещений: {rooms.length}, {m2(area)} м².
          </p>
          {typeof shown.total_usd === "number" && (
            <>
              <h3 className="mt-4 text-h3 text-ink">Смета</h3>
              <p className="text-body-sm text-ink-2">
                {formatUsd(shown.total_usd)}
                {shown.contingency_pct ? ` с запасом ${shown.contingency_pct} %` : ""}
                {shown.accuracy ? ` · ${shown.accuracy}` : ""}
              </p>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}
