import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Eye, Upload } from "lucide-react";
import { useState } from "react";

import { AtComputer } from "@/components/AtComputer";
import { BaseGeometryConfirmDialog } from "@/components/BaseGeometryConfirmDialog";
import { Badge, Button, Card, Notice, YourTurn, formatDay } from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { useIsPhone } from "@/lib/useIsPhone";
import { StandardLink } from "@/pages/StandardPage";
import type { OwnPortal, PlotObject, ReturnPart, WorkFile, WorkReturn, WorkSection } from "@/types/api";

/** Lines of a part shown before «Показать все»: a tidied file brings hundreds. */
const SHOWN = 12;

/**
 * «Файлы для работы»: what each person takes into their own program and what they return.
 * A returned file is kept with its difference; nothing changes until the one who leads the
 * object writes it in (work plan, steps 2 and 3).
 */
export function WorkFiles() {
  const { user } = useAuth();
  const filesQ = useQuery({ queryKey: ["work-files"], queryFn: api.getWorkFiles });
  if (filesQ.isError) {
    return <Notice tone="danger" title="Не удалось получить список файлов">{filesQ.error.message}</Notice>;
  }
  const sections = filesQ.data?.sections ?? [];
  return (
    <div className="flex flex-col gap-6">
      <div className="-mb-3 flex justify-end">
        <StandardLink />
      </div>
      {(filesQ.data?.refused ?? []).length > 0 && (
        <Notice tone="attention" title="Запись раздела не читается: раздел не показан">
          {(filesQ.data?.refused ?? []).map((why) => (
            <div key={why}>{why}</div>
          ))}
        </Notice>
      )}
      <Card>
        {sections.map((section) => (
          <SectionRow key={section.key} section={section} />
        ))}
      </Card>
      {sections.map(
        (section) =>
          section.waiting && (
            <ReturnPanel
              key={`${section.key}-${section.waiting.number}`}
              section={section}
              came={section.waiting}
              canDecide={hasRole(user, "gip")}
            />
          ),
      )}
      <PlotObjects canDecide={hasRole(user, "gip")} />
    </div>
  );
}

/** The day alone, as the person's clock has it: «с 26 декабря» reads, «с сегодня, 13:16» does not. */
function onDay(iso: string): string {
  const d = new Date(iso);
  const two = (n: number) => String(n).padStart(2, "0");
  return formatDay(`${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`);
}

/** A queued job by its id, from the list the page already follows. */
function useJob(id: string | undefined) {
  const jobsQ = useQuery({ queryKey: ["jobs"], queryFn: api.listJobs, enabled: Boolean(id) });
  return id ? (jobsQ.data ?? []).find((job) => job.id === id) : undefined;
}

function FileLinks({ files }: { files: WorkFile[] }) {
  return (
    <ul className="flex min-w-64 flex-[1.5] flex-col gap-1">
      {files.map((file) => (
        <li key={file.name}>
          <a
            href={file.url}
            className="inline-flex items-center gap-2 text-label text-brand hover:underline"
            {...(file.view ? { target: "_blank", rel: "noreferrer" } : { download: file.name })}
          >
            {file.view ? (
              <Eye className="size-4 shrink-0" aria-hidden="true" />
            ) : (
              <Download className="size-4 shrink-0" aria-hidden="true" />
            )}
            {/* a long file name breaks inside its column, never runs under the button beside it */}
            <span className="min-w-0 [overflow-wrap:anywhere]">{file.name}</span>
            {file.view && <span className="shrink-0 text-body-sm text-ink-2">посмотреть</span>}
          </a>
        </li>
      ))}
    </ul>
  );
}

/**
 * «Объекты участка»: every object comes by a file its author detailed in their own program.
 * A zone waits for its file; an object that stands gives its file, its plan and its quantities.
 */
function PlotObjects({ canDecide }: { canDecide: boolean }) {
  const objectsQ = useQuery({ queryKey: ["plot-objects"], queryFn: api.getPlotObjects });
  if (objectsQ.isError) {
    return <Notice tone="danger" title="Не удалось получить объекты участка">{objectsQ.error.message}</Notice>;
  }
  const view = objectsQ.data;
  return (
    <>
      <Card>
        <div className="border-b border-line p-6">
          <h2 className="text-h2 text-ink">Объекты участка</h2>
          <p className="text-body-sm text-ink-2">
            Каждый объект автор прорабатывает в своей программе отдельным файлом и возвращает
            выгрузкой IFC. План и объёмы портал делает из этого файла сам.
          </p>
        </div>
        {objectsQ.isPending && (
          <p role="status" className="p-6 text-body-sm text-ink-2">
            Читаю файл участка: в первый раз это около минуты…
          </p>
        )}
        {view?.note && <p className="p-6 text-body-sm text-ink-2">{view.note}</p>}
        {view?.objects.map((object) => <ObjectRow key={object.name} object={object} />)}
      </Card>
      {view?.objects.map(
        (object) =>
          object.waiting && (
            <ReturnPanel
              key={`object-${object.waiting.number}`}
              section={{ key: "object", title: object.name, package: false }}
              came={object.waiting}
              canDecide={canDecide}
            />
          ),
      )}
    </>
  );
}

/** The object's own portal stands on the server this page came from, on a port of its own. */
function ownAddress(own: OwnPortal): string {
  const secure = window.location.protocol === "https:";
  return `${window.location.protocol}//${window.location.hostname}:${secure ? own.https : own.http}/`;
}

function ObjectRow({ object }: { object: PlotObject }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const returnM = useMutation({
    mutationFn: (file: File) => api.returnPlotObject(object.name, file),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
  const job = useJob(returnM.data?.id);
  const stands = object.kind === "object";
  const { waiting } = object;
  const label = stands ? "Вернуть новый файл" : "Вернуть файл объекта";
  const busy = returnM.isPending || (job !== undefined && job.status !== "succeeded" && job.status !== "failed");
  return (
    <div className="flex flex-wrap items-start gap-x-8 gap-y-3 border-b border-line p-6 last:border-b-0">
      <div className="min-w-64 flex-[2]">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-h3 text-ink">{object.name}</h3>
          {stands && object.since && <Badge variant="ok">в модели участка с {onDay(object.since)}</Badge>}
          {waiting && hasRole(user, "gip") && <YourTurn />}
        </div>
        <p className="text-body-sm text-ink-2">
          {object.note}
          {stands && object.file_at && ` Файл автора от ${onDay(object.file_at)}`}
        </p>
        {object.own && (
          <p className="mt-1 text-body-sm text-ink-2">
            Разделы, пакеты и выпуски этого здания ведутся в его собственном портале:{" "}
            <a className="text-brand hover:underline" href={ownAddress(object.own)}>
              {object.own.name}
              {object.own.code && ` (${object.own.code})`}
            </a>
            . Вход тем же ключом.
          </p>
        )}
        {waiting && (
          <p className="mt-1 text-body-sm text-ink-2">
            Вернул {waiting.by}: {formatDay(waiting.at, true)}
          </p>
        )}
      </div>
      <FileLinks files={object.files} />
      {hasRole(user, "foreman") && (
        <span className="flex flex-col items-end gap-1">
          <Button asChild variant="secondary" loading={busy}>
            <label className="cursor-pointer">
              <Upload aria-hidden="true" />
              {label}
              <input
                type="file"
                accept=".ifc"
                className="sr-only"
                aria-label={`${label}: ${object.name}`}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) returnM.mutate(file);
                  e.target.value = "";
                }}
              />
            </label>
          </Button>
          {busy && (
            <span role="status" className="max-w-72 text-right text-body-sm text-ink-2">
              {job ? `${job.progress_pct}% · ${job.step_message}` : "Отправляю файл…"}
            </span>
          )}
          {(returnM.isError || job?.status === "failed") && (
            <span role="alert" className="max-w-72 text-right text-body-sm text-danger-ink">
              {returnM.error?.message ?? job?.error ?? "Файл не принят."}
            </span>
          )}
        </span>
      )}
    </div>
  );
}

function SectionRow({ section }: { section: WorkSection }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const returnM = useMutation({
    mutationFn: (files: File[]) => api.returnWorkFiles(section.key, files),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["work-files"] }),
  });
  const { waiting, last_applied: last } = section;
  return (
    <div className="flex flex-wrap items-start gap-x-8 gap-y-3 border-b border-line p-6 last:border-b-0">
      <div className="min-w-64 flex-[2]">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-h2 text-ink">{section.title}</h2>
          {waiting && hasRole(user, "gip") && <YourTurn />}
        </div>
        <p className="text-body-sm text-ink-2">{section.note}</p>
        {waiting ? (
          <p className="mt-1 text-body-sm text-ink-2">
            Вернул {waiting.by}: {formatDay(waiting.at, true)}
          </p>
        ) : (
          last?.applied && (
            <p className="mt-1 text-body-sm text-ink-2">
              Последняя правка внесена: {formatDay(last.applied.at)}
            </p>
          )
        )}
      </div>
      <FileLinks files={section.files} />
      {section.accepts.length > 0 && hasRole(user, "foreman") && (
        <span className="flex flex-col items-end gap-1">
          <Button asChild variant="secondary" loading={returnM.isPending}>
            <label className="cursor-pointer">
              <Upload aria-hidden="true" />
              Вернуть файл
              <input
                type="file"
                accept={section.accepts.join(",")}
                multiple={section.several}
                className="sr-only"
                aria-label={`Вернуть файл: ${section.title}`}
                onChange={(e) => {
                  const files = Array.from(e.target.files ?? []);
                  if (files.length) returnM.mutate(files);
                  e.target.value = "";
                }}
              />
            </label>
          </Button>
          {returnM.isPending && (
            <span role="status" className="text-body-sm text-ink-2">
              Сравниваю с тем, что лежит в портале…
            </span>
          )}
          {returnM.isError && (
            <span role="alert" className="max-w-72 text-right text-body-sm text-danger-ink">
              {returnM.error.message}
            </span>
          )}
        </span>
      )}
    </div>
  );
}

function PartList({ part }: { part: ReturnPart }) {
  const [all, setAll] = useState(false);
  const lines = all ? part.lines : part.lines.slice(0, SHOWN);
  return (
    <div>
      <h3 className="text-label text-ink">
        {part.title} · {part.lines.length}
      </h3>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-body-sm text-ink">
        {lines.map((line, i) => (
          <li key={i}>{line}</li>
        ))}
      </ul>
      {part.lines.length > SHOWN && (
        <Button variant="quiet" size="sm" className="mt-1" onClick={() => setAll(!all)}>
          {all ? "Свернуть" : `Показать все: ${part.lines.length}`}
        </Button>
      )}
    </div>
  );
}

function Choice({
  checked,
  onChange,
  children,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  children: React.ReactNode;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 size-4"
      />
      <span>{children}</span>
    </label>
  );
}

function ReturnPanel({
  section,
  came,
  canDecide,
}: {
  section: Pick<WorkSection, "key" | "title" | "package">;
  came: WorkReturn;
  canDecide: boolean;
}) {
  const qc = useQueryClient();
  const phone = useIsPhone();
  const isBase = section.key === "base";
  const isObject = section.key === "object";
  const [removeMissing, setRemoveMissing] = useState(false);
  const [windows, setWindows] = useState(false);
  const [taken, setTaken] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const applyM = useMutation({
    mutationFn: () => api.applyWorkReturn(section.key, came.number, { removeMissing, windows, taken }),
    onSuccess: () => {
      setConfirm(false);
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: () => setConfirm(false),
  });
  const dismissM = useMutation({
    mutationFn: () => api.dismissWorkReturn(section.key, came.number),
    onSuccess: () =>
      void qc.invalidateQueries({ queryKey: [isObject ? "plot-objects" : "work-files"] }),
  });
  const applying = useJob(applyM.data?.id);
  const { choices } = came;
  const hasChoices = choices.remove_missing || choices.windows || choices.new.length > 0 || choices.missing > 0;
  const withPackage = section.package !== false;
  const applyLabel = isObject
    ? "Внести в модель участка"
    : isBase
      ? "Внести в основу и пересобрать"
      : withPackage
        ? `Внести и пересобрать пакет «${section.title}»`
        : "Внести и пересобрать листы";

  return (
    <Card>
      <div className="flex flex-wrap items-start gap-3 border-b border-line p-6">
        <div className="min-w-64 flex-1">
          <h2 className="text-h2 text-ink">{section.title}: что изменено в возвращённом файле</h2>
          <p className="text-body-sm text-ink-2">
            {came.files.map((file, i) => (
              <span key={file.name}>
                {i > 0 && ", "}
                <a
                  href={file.url}
                  className="text-brand hover:underline"
                  {...(file.view ? { target: "_blank", rel: "noreferrer" } : { download: file.name })}
                >
                  {file.name}
                </a>
              </span>
            ))}
            . Пока правку не внесут, ничего не меняется.
          </p>
        </div>
        <Badge variant="attention">Не внесено</Badge>
      </div>

      {came.parts.length === 0 ? (
        <p className="p-6 text-body text-ink">
          Разницы нет: файл совпадает с тем, что лежит в портале.
        </p>
      ) : (
        <div className="grid gap-x-10 gap-y-6 p-6 wide:grid-cols-2">
          {came.parts.map((part) => (
            <PartList key={part.key} part={part} />
          ))}
        </div>
      )}

      {canDecide && hasChoices && !came.blocked && (
        <div className="flex flex-col gap-3 border-t border-line p-6">
          <h3 className="text-label text-ink">Внести только по вашему слову</h3>
          {choices.remove_missing && (
            <Choice checked={removeMissing} onChange={setRemoveMissing}>
              Убрать точки, которых нет на чертеже
            </Choice>
          )}
          {choices.windows && (
            <Choice checked={windows} onChange={setWindows}>
              Добавить окна в свободные отверстия
            </Choice>
          )}
          {choices.new.map((name) => (
            <Choice
              key={name}
              checked={taken.includes(name)}
              onChange={(on) => setTaken(on ? [...taken, name] : taken.filter((n) => n !== name))}
            >
              {isObject ? "Взять на участок из обстановки файла" : "Взять в основу новый предмет"}: {name}
            </Choice>
          ))}
          {choices.missing > 0 && (
            <Choice checked={removeMissing} onChange={setRemoveMissing}>
              {isObject ? "Убрать с участка всё, чего в новом файле нет" : "Убрать из основы всё, чего нет в файле"}
              : {choices.missing}. Скрытые предметы в файл не попадают: сначала убедитесь, что они
              именно удалены.
            </Choice>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 border-t border-line p-6">
        {came.blocked && <p className="w-full text-body-sm text-ink">{came.blocked}</p>}
        {!canDecide ? (
          <p className="text-body-sm text-ink-2">Правку вносит ГИП.</p>
        ) : applyM.isSuccess && applying?.status !== "failed" ? (
          <p role="status" className="text-body-sm text-ink">
            Правка вносится: ход работы виден вверху страницы.
          </p>
        ) : (
          <>
            {!came.blocked &&
              (phone ? (
                <AtComputer
                  className="flex w-full flex-col gap-3"
                  what="Внесение правки"
                  why={
                    isObject
                      ? "Модель участка пересоберётся: сверьте разницу на большом экране."
                      : "Листы и ведомости пересоберутся новой версией: сверьте разницу на большом экране."
                  }
                />
              ) : (
                <Button
                  loading={applyM.isPending}
                  onClick={() => (isBase || isObject ? setConfirm(true) : applyM.mutate())}
                >
                  {applyLabel}
                </Button>
              ))}
            <Button variant="secondary" loading={dismissM.isPending} onClick={() => dismissM.mutate()}>
              Не вносить
            </Button>
            {!came.blocked && !phone && (
              <span className="text-body-sm text-ink-2">
                {isObject
                  ? "Займёт несколько минут. Старый дом, пакеты и смета не меняются."
                  : withPackage
                    ? "Займёт около минуты. Прежняя версия останется в архиве."
                    : "Таблица и листы обновятся сразу. Возвращённый файл сохранится."}
              </span>
            )}
          </>
        )}
        {(applyM.isError || dismissM.isError || applying?.status === "failed") && (
          <p role="alert" className="w-full text-body-sm text-danger-ink">
            {(applyM.error ?? dismissM.error)?.message ?? applying?.error ?? "Правка не внесена."}
          </p>
        )}
      </div>

      <BaseGeometryConfirmDialog
        open={confirm}
        actionLabel={
          isObject
            ? `Объект «${section.title}» из возвращённого файла встанет в модель участка`
            : "Правка из возвращённого файла: дом, участок и всё, что от них считается"
        }
        {...(isObject && {
          title: "Изменение модели участка",
          points: [
            "Модель участка и её виды пересоберутся. Прежняя модель останется в архиве: вернуть её можно только вручную.",
            "Старый дом, пакеты и смета не меняются.",
          ],
          consent: "Я, как ГИП, подтверждаю изменение модели участка.",
        })}
        loading={applyM.isPending}
        onCancel={() => setConfirm(false)}
        onConfirm={() => applyM.mutate()}
      />
    </Card>
  );
}
