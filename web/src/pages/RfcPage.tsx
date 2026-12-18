import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertOctagon, Camera, Check, Plus, X } from "lucide-react";
import * as React from "react";

import { Badge, Button, Card, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import type { DomainCode, RfcItem } from "@/types/api";

const DOMAINS: Array<{ code: DomainCode; label: string }> = [
  { code: "D01_Architecture_Layout", label: "D01 Архитектура / Каркас" },
  { code: "D02_Electrical_Automation", label: "D02 Электрика" },
  { code: "D03_MEP_HVAC_Plumbing", label: "D03 ОВ / ВК / Котельная" },
  { code: "D04_Custom_Fabrication", label: "D04 Мебель / Металл" },
  { code: "D05_Visuals_Landscape", label: "D05 Визуал / Ландшафт" },
];

const STATUS_BADGE: Record<RfcItem["status"], { label: string; variant: "amber" | "green" | "red" | "neutral" }> = {
  open: { label: "На рассмотрении", variant: "amber" },
  approved: { label: "Согласовано", variant: "green" },
  rejected: { label: "Отклонено", variant: "red" },
  resolved: { label: "Выполнено", variant: "neutral" },
};

export function RfcPage() {
  const qc = useQueryClient();
  const rfcsQ = useQuery({ queryKey: ["rfcs"], queryFn: api.listRfcs });

  const [title, setTitle] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [originDomain, setOriginDomain] = React.useState<DomainCode>("D02_Electrical_Automation");
  const [affectedDomains, setAffectedDomains] = React.useState<DomainCode[]>([
    "D01_Architecture_Layout",
    "D02_Electrical_Automation",
  ]);
  const [author, setAuthor] = React.useState("");
  const [redZone, setRedZone] = React.useState(false);
  const [photo, setPhoto] = React.useState<File | null>(null);
  const [feedback, setFeedback] = React.useState<string | null>(null);

  const createM = useMutation({
    mutationFn: api.createRfc,
    onSuccess: (created) => {
      setTitle("");
      setDescription("");
      setPhoto(null);
      setRedZone(false);
      setFeedback(`Создан запрос ${created.id}.`);
      void qc.invalidateQueries({ queryKey: ["rfcs"] });
    },
  });

  const statusM = useMutation({
    mutationFn: ({ id, status }: { id: string; status: RfcItem["status"] }) =>
      api.updateRfcStatus(id, status),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["rfcs"] }),
  });

  const toggleDomain = (code: DomainCode) => {
    setAffectedDomains((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code],
    );
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !description.trim() || !author.trim()) return;
    createM.mutate({
      title,
      description,
      origin_domain: originDomain,
      affected_domains: affectedDomains.length > 0 ? affectedDomains : [originDomain],
      author,
      red_zone: redZone,
      photo,
    });
  };

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      <Card className="p-6 lg:col-span-5">
        <h2 className="text-lg font-semibold text-stone-900">Новый запрос на правку (RFC)</h2>
        <p className="mt-1 text-sm text-stone-600">
          Единый канал вместо чатов: фото с объекта + оценка влияния на домены <code>D01–D05</code>.
        </p>

        {feedback && (
          <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-900">
            {feedback}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label className="mb-1 block text-xs font-semibold text-stone-700">Заголовок *</label>
            <Input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Например: Перенести вывод вытяжки на 250 мм"
              required
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">
                Инициатор (ФИО / роль) *
              </label>
              <Input
                value={author}
                onChange={(e) => setAuthor(e.target.value)}
                placeholder="Прораб / Мастер"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">
                Исходный домен
              </label>
              <select
                value={originDomain}
                onChange={(e) => setOriginDomain(e.target.value as DomainCode)}
                className="w-full min-h-[40px] rounded-lg border border-stone-300 bg-white px-3 text-sm"
              >
                {DOMAINS.map((d) => (
                  <option key={d.code} value={d.code}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-stone-700">
              Затронутые разделы (Кросс-аудит)
            </label>
            <div className="flex flex-wrap gap-2">
              {DOMAINS.map((d) => {
                const active = affectedDomains.includes(d.code);
                return (
                  <button
                    key={d.code}
                    type="button"
                    onClick={() => toggleDomain(d.code)}
                    className={`min-h-[36px] rounded-lg border px-2.5 text-xs font-medium transition-colors ${
                      active
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-stone-200 bg-stone-50 text-stone-700 hover:bg-stone-100"
                    }`}
                  >
                    {d.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-stone-700">
              Суть изменения и привязки (мм) *
            </label>
            <Textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Опишите причину, размеры в мм и что требуется от смежников..."
              required
            />
          </div>

          <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-red-200 bg-red-50/70 p-3 text-xs text-red-950">
            <input
              type="checkbox"
              checked={redZone}
              onChange={(e) => setRedZone(e.target.checked)}
              className="mt-0.5 size-4"
            />
            <span>
              <strong>Красная зона:</strong> затрагивает несущие конструкции, газ или электробезопасность
              (требуется подпись профильного инженера).
            </span>
          </label>

          <label className="flex min-h-[44px] cursor-pointer items-center justify-center gap-2 rounded-lg border border-dashed border-stone-300 bg-stone-50 px-4 text-sm font-medium text-stone-700 hover:bg-stone-100">
            <Camera className="size-4" />
            {photo ? `Фото: ${photo.name}` : "Прикрепить фото с объекта (необязательно)"}
            <input
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
            />
          </label>

          <Button type="submit" className="w-full" loading={createM.isPending}>
            <Plus className="size-4" />
            Отправить запрос RFC
          </Button>
        </form>
      </Card>

      <Card className="p-6 lg:col-span-7">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-stone-900">
            Журнал запросов ({rfcsQ.data?.length ?? 0})
          </h2>
          <Badge variant="neutral">02_WORK_IN_PROGRESS/rfc_register.json</Badge>
        </div>

        <div className="mt-4 space-y-4">
          {(rfcsQ.data ?? []).length === 0 ? (
            <div className="rounded-xl border border-stone-200 bg-stone-50 p-8 text-center text-sm text-stone-500">
              Запросов на изменение пока нет.
            </div>
          ) : (
            (rfcsQ.data ?? []).map((rfc) => {
              const badge = STATUS_BADGE[rfc.status];
              return (
                <div
                  key={rfc.id}
                  className="rounded-xl border border-stone-200 p-4 transition-colors hover:border-stone-300"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-bold text-stone-500">{rfc.id}</span>
                        <Badge variant={badge.variant}>{badge.label}</Badge>
                        {rfc.red_zone && (
                          <Badge variant="red">
                            <AlertOctagon className="size-3.5" /> Красная зона
                          </Badge>
                        )}
                      </div>
                      <h3 className="mt-1.5 text-base font-semibold text-stone-900">{rfc.title}</h3>
                    </div>
                    <span className="text-xs text-stone-500">{rfc.author}</span>
                  </div>

                  <p className="mt-2 text-sm text-stone-700">{rfc.description}</p>

                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {rfc.affected_domains.map((dom) => (
                      <Badge key={dom} variant="neutral">
                        {dom}
                      </Badge>
                    ))}
                  </div>

                  {rfc.photo_url && (
                    <div className="mt-3">
                      <a href={rfc.photo_url} target="_blank" rel="noreferrer">
                        <img
                          src={rfc.photo_url}
                          alt={rfc.title}
                          className="max-h-48 rounded-lg border border-stone-200 object-cover"
                        />
                      </a>
                    </div>
                  )}

                  {rfc.status === "open" && (
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        variant="success"
                        onClick={() => statusM.mutate({ id: rfc.id, status: "approved" })}
                      >
                        <Check className="size-3.5" /> Согласовать
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => statusM.mutate({ id: rfc.id, status: "rejected" })}
                      >
                        <X className="size-3.5" /> Отклонить
                      </Button>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </Card>
    </div>
  );
}
