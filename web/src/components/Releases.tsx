import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";

import { AtComputer } from "@/components/AtComputer";
import { Badge, Button, Card, Dialog, Input, Label, Notice, formatDay } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { useIsPhone } from "@/lib/useIsPhone";
import type { ReleaseNext, ReleaseSummary } from "@/types/api";

const money = (usd: number) =>
  `${usd > 0 ? "+" : usd < 0 ? "−" : ""}${Math.abs(usd).toLocaleString("ru-RU")} USD`;
const amount = (n: number) => n.toLocaleString("ru-RU");

/** «Электрика v1.8 · Отопление и вода v1.7»: the versions of a release in one line. */
function versions(packages: Record<string, string>, titles: Record<string, string>) {
  const line = Object.entries(packages)
    .map(([key, version]) => `${titles[key] ?? key} ${version}`)
    .join(" · ");
  return line || "Дом, таблицы разделов и файлы для работы; пакетов пока нет";
}

/**
 * «Выпуски»: the sets of versions the ГИП admitted. A release never changes; a new edit is a
 * new release (work plan, steps 6 and 8). The team reads them, only the ГИП makes one.
 */
export function Releases() {
  const { user } = useAuth();
  const phone = useIsPhone();
  const [asking, setAsking] = useState(false);
  const listQ = useQuery({ queryKey: ["releases"], queryFn: api.listReleases });
  if (listQ.isError) {
    return <Notice tone="danger" title="Не удалось получить выпуски">{listQ.error.message}</Notice>;
  }
  const releases = listQ.data ?? [];
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3 p-6">
        <div className="min-w-64 flex-1">
          <h2 className="text-h2 text-ink">Выпуски</h2>
          <p className="text-body-sm text-ink-2">
            Выпуск — набор версий, который допустил ГИП: дом, таблицы разделов, листы, пакеты, смета.
            После допуска он не меняется.
          </p>
        </div>
        {hasRole(user, "gip") &&
          (phone ? (
            <AtComputer
              what="Допуск выпуска"
              why="Выпуск нельзя изменить: сверьте версии и пересечения на большом экране."
            />
          ) : (
            <Button onClick={() => setAsking(true)}>Допустить выпуск</Button>
          ))}
      </div>
      {listQ.isSuccess && releases.length === 0 && (
        <div className="border-t border-line p-6">
          <p className="text-body-sm text-ink-2">
            Выпусков ещё нет. Первый появится, когда ГИП допустит набор версий.
          </p>
        </div>
      )}
      {releases.map((release, i) => (
        <ReleaseRow key={release.number} release={release} previous={releases[i + 1]} latest={i === 0} />
      ))}
      {asking && <ConfirmRelease onClose={() => setAsking(false)} />}
    </Card>
  );
}

function Clashes({ lines }: { lines: string[] }) {
  const [open, setOpen] = useState(false);
  if (lines.length === 0) return <>Пересечений разделов нет.</>;
  return (
    <>
      Пересечений разделов: {lines.length} ·{" "}
      <button type="button" className="text-label text-brand hover:underline" onClick={() => setOpen(!open)}>
        {open ? "скрыть" : "показать"}
      </button>
      {open && (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-ink">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
    </>
  );
}

function ReleaseRow({
  release,
  previous,
  latest,
}: {
  release: ReleaseSummary;
  previous?: ReleaseSummary;
  latest: boolean;
}) {
  const titles = Object.fromEntries(release.albums.map((a) => [a.key, a.title]));
  const album = (name: string) => `/api/releases/${release.number}/album/${name}`;
  return (
    <div className="flex flex-wrap items-start gap-x-8 gap-y-3 border-t border-line p-6">
      <div className="min-w-64 flex-[2]">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-h3 text-ink">Выпуск {release.number}</h3>
          {release.broken.length === 0 ? (
            <Badge variant="ok">Файлы на месте</Badge>
          ) : (
            <Badge variant="danger">Изменено файлов после выпуска: {release.broken.length}</Badge>
          )}
        </div>
        <p className="text-body-sm text-ink-2">
          {formatDay(release.at, true)} · допустил {release.by}
          {release.note && ` · «${release.note}»`}
        </p>
        <p className="mt-2 text-body-sm text-ink-2">{versions(release.packages, titles)}</p>
        <div className="mt-2 text-body-sm text-ink-2">
          <Clashes lines={release.clashes} />
        </div>
        {latest && previous && <Changed a={previous.number} b={release.number} titles={titles} />}
      </div>
      <ul className="flex min-w-56 flex-1 flex-col gap-1">
        {[{ key: "client", title: "Альбом заказчику, один PDF" }, ...release.albums.map((a) => ({ key: a.key, title: `Подрядчику: ${a.title}` }))].map(
          (a) => (
            <li key={a.key}>
              <a
                href={album(a.key)}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-2 text-label text-brand hover:underline"
              >
                <Download className="size-4" aria-hidden="true" />
                {a.title}
              </a>
            </li>
          ),
        )}
      </ul>
    </div>
  );
}

/** What the latest release changed against the one before it: lines of materials in money. */
function Changed({ a, b, titles }: { a: number; b: number; titles: Record<string, string> }) {
  const [files, setFiles] = useState(false);
  const compareQ = useQuery({ queryKey: ["releases", "compare", a, b], queryFn: () => api.compareReleases(a, b) });
  const says = compareQ.data;
  if (!says) return null;
  return (
    <div className="mt-4">
      <h4 className="text-label text-ink">Что изменилось с выпуска {a}</h4>
      {says.files.length === 0 ? (
        <p className="text-body-sm text-ink-2">Ничего: файлы те же.</p>
      ) : (
        <ul className="mt-1 list-disc space-y-1 pl-5 text-body-sm text-ink">
          {says.lines.map((line) => (
            <li key={`${line.package}-${line.name}`}>
              {titles[line.package] ?? line.package}: {line.name} — {amount(line.was)} → {amount(line.now)},{" "}
              {money(line.money)}
            </li>
          ))}
          <li>
            <strong>Разница сметы: {money(says.money)}</strong> · изменено файлов: {says.files.length} ·{" "}
            <button type="button" className="text-label text-brand hover:underline" onClick={() => setFiles(!files)}>
              {files ? "скрыть файлы" : "показать файлы"}
            </button>
          </li>
        </ul>
      )}
      {files && (
        <ul className="mt-2 space-y-1 text-body-sm text-ink-2">
          {says.files.map((f) => (
            <li key={f.path}>
              {f.change}: {f.path.split("/").pop()} <span className="text-ink-3">· {f.group}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function ConfirmRelease({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const nextQ = useQuery({ queryKey: ["releases", "next"], queryFn: api.getNextRelease, gcTime: 0 });
  const makeM = useMutation({
    mutationFn: () => api.makeRelease(note),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["releases"] });
      void qc.invalidateQueries({ queryKey: ["shown"] });
      void qc.invalidateQueries({ queryKey: ["start"] });
      onClose();
    },
  });
  const next: ReleaseNext | undefined = nextQ.data;
  return (
    <Dialog
      open
      onClose={onClose}
      title={next ? `Допустить выпуск ${next.number}?` : "Допустить выпуск?"}
      description="В выпуск войдёт всё как есть сейчас. Изменить его потом нельзя: новая правка — новый выпуск."
    >
      <div className="space-y-4">
        {nextQ.isError && (
          <Notice tone="danger" title="Выпуск сейчас не собрать">{nextQ.error.message}</Notice>
        )}
        {next && (
          <ul className="list-disc space-y-1 pl-5 text-body-sm text-ink">
            <li>{versions(next.packages, next.titles)}</li>
            <li>
              <Clashes lines={next.clashes} />
              {next.clashes.length > 0 && " Они останутся записаны в выпуске."}
            </li>
          </ul>
        )}
        <div className="space-y-1">
          <Label htmlFor="release-note">Зачем этот выпуск (необязательно)</Label>
          <Input
            id="release-note"
            value={note}
            maxLength={300}
            placeholder="Перед электромонтажом"
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
        {makeM.isError && (
          <Notice tone="danger" title="Выпуск не сделан">{makeM.error.message}</Notice>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Отмена
          </Button>
          <Button disabled={!next} loading={makeM.isPending} onClick={() => makeM.mutate()}>
            Допустить выпуск
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
