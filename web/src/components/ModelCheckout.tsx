import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Download, ExternalLink, Upload } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

import { Badge, Button, Dialog, Field, Input, Notice, Panel, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import type { ModelChange, ModelCheckoutView, ModelReturnPreview, ModelReturnResult } from "@/types/api";

/** «1 изменение», «2 изменения», «5 изменений». */
export function changesWord(n: number): string {
  const tens = n % 100;
  const ones = n % 10;
  if (tens >= 11 && tens <= 14) return `${n} изменений`;
  if (ones === 1) return `${n} изменение`;
  if (ones >= 2 && ones <= 4) return `${n} изменения`;
  return `${n} изменений`;
}

function since(at: string | null): string {
  return at ? new Date(at).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" }) : "";
}

/**
 * «Правка у себя» and «Редактор у себя» beside the model (plan К11): take the project into the
 * stock editor on one's own computer, return it, or take it off editing.
 */
export function ModelCheckoutPanel() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["model-checkout"], queryFn: api.modelCheckout, refetchInterval: 60_000 });
  const [importUrl, setImportUrl] = React.useState<string | null>(null);
  const [returning, setReturning] = React.useState(false);
  const [releasing, setReleasing] = React.useState(false);
  const takeM = useMutation({
    mutationFn: api.takeModel,
    onSuccess: (view) => {
      qc.setQueryData(["model-checkout"], view);
      setImportUrl(view.import_url);
    },
  });
  // After a reload, or when the editor was not running: a fresh link to the same project.
  const linkM = useMutation({
    mutationFn: api.relinkModel,
    onSuccess: (view) => {
      setImportUrl(view.import_url);
      if (view.import_url) window.open(view.import_url, "_blank", "noopener");
    },
  });
  const releaseM = useMutation({
    mutationFn: api.releaseModel,
    onSuccess: (view) => {
      qc.setQueryData(["model-checkout"], view);
      setImportUrl(null);
      setReleasing(false);
    },
  });
  const view = q.data;
  // Only for those who may take it (the ГИП, a design lead) or have it: others edit nothing here.
  if (!view || !(view.can_take || view.mine || view.can_release)) return null;
  const others = view.taken && !view.mine;

  return (
    <>
      <Panel title="Правка у себя">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-body-sm">
          <dt className="text-ink-2">Версия проекта</dt>
          <dd className="font-mono text-data text-ink">{view.project_version ?? "—"}</dd>
          <dt className="text-ink-2">На правке</dt>
          <dd className="text-ink">
            {!view.taken ? "Никто" : `${view.mine ? "Вы" : view.taken_by} · с ${since(view.taken_at)}`}
          </dd>
        </dl>
        {!view.taken && (
          <>
            <p className="text-body-sm text-ink-2">
              Портал отметит, что проект у вас, и даст его файлом. Файл открывается в редакторе Pascal на
              вашем компьютере.
            </p>
            <Button block disabled={takeM.isPending} onClick={() => takeM.mutate()}>
              <Download aria-hidden="true" />
              Взять на правку
            </Button>
            <p className="text-caption text-ink-2">
              Берёт тот, кто ведёт объект или раздел дизайна. В портале с проектом продолжают работать.
            </p>
          </>
        )}
        {view.mine && (
          <>
            <Notice tone="info" title="Пока проект у вас, его могут менять и в портале">
              При возврате портал сверит обе правки и покажет, где они совпали.
            </Notice>
            <Button asChild block>
              <a href="/api/pascal/checkout/download" download>
                <Download aria-hidden="true" />
                Скачать файл проекта
              </a>
            </Button>
            <p className="text-body-sm text-ink-2">
              В редакторе у себя: Settings → Load build → этот файл. Закончив: Settings → Save build.
            </p>
            {importUrl ? (
              <a
                className="inline-flex items-center gap-2 text-body-sm text-brand underline"
                href={importUrl}
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink className="size-4" aria-hidden="true" />
                Открыть сразу в редакторе на этом компьютере
              </a>
            ) : (
              <Button block variant="quiet" disabled={linkM.isPending} onClick={() => linkM.mutate()}>
                <ExternalLink aria-hidden="true" />
                Открыть сразу в редакторе на этом компьютере
              </Button>
            )}
            <Button block variant="secondary" onClick={() => setReturning(true)}>
              <Upload aria-hidden="true" />
              Вернуть с правкой
            </Button>
          </>
        )}
        {view.can_release && (
          <Button block variant="quiet" disabled={releaseM.isPending} onClick={() => setReleasing(true)}>
            Снять с правки без изменений
          </Button>
        )}
        {(takeM.isError || releaseM.isError || linkM.isError) && (
          <Notice tone="danger" title="Не получилось">
            {(takeM.error ?? releaseM.error ?? linkM.error)?.message}
          </Notice>
        )}
      </Panel>
      <Panel title="Редактор у себя">
        <p className="text-body-sm text-ink">
          Нужен редактор Pascal на вашем компьютере, той же версии, что на сервере
          {view.editor_version ? ` (${view.editor_version})` : ""}.
        </p>
        <Button asChild variant="quiet" size="sm">
          <Link to="/help#model-at-home">
            <BookOpen aria-hidden="true" />
            Как установить и выгрузить файл
          </Link>
        </Button>
        <p className="text-body-sm text-ink-2">
          «Открыть сразу» работает, если редактор запущен на порту 3311 и компьютер доверяет сертификату
          портала. Файлом — всегда.
        </p>
      </Panel>
      {/* Stays open after the return, when the project is no longer on editing: it shows the result. */}
      {(view.mine || returning) && (
        <ReturnSheet
          open={returning}
          view={view}
          onClose={() => setReturning(false)}
          onDone={() => {
            setImportUrl(null);
            void qc.invalidateQueries({ queryKey: ["model-checkout"] });
            void qc.invalidateQueries({ queryKey: ["issues"] });
            void qc.invalidateQueries({ queryKey: ["jobs"] });
          }}
        />
      )}
      <Dialog
        open={releasing}
        onClose={() => setReleasing(false)}
        title="Снять проект с правки без изменений?"
        description={
          others
            ? `Проект на правке у ${view.taken_by}. Нельзя отменить: вернуть его правку этим файлом будет нельзя.`
            : "Нельзя отменить: вернуть правку этим файлом будет нельзя. Проект в портале останется как есть."
        }
      >
        <div className="flex flex-wrap justify-end gap-3">
          <Button variant="secondary" onClick={() => setReleasing(false)}>
            Отмена
          </Button>
          <Button disabled={releaseM.isPending} onClick={() => releaseM.mutate()}>
            Снять с правки
          </Button>
        </div>
      </Dialog>
    </>
  );
}

function ReturnSheet({
  open,
  view,
  onClose,
  onDone,
}: {
  open: boolean;
  view: ModelCheckoutView;
  onClose: () => void;
  onDone: () => void;
}) {
  const [file, setFile] = React.useState<File | null>(null);
  const [keepMine, setKeepMine] = React.useState<Set<string>>(new Set());
  const [result, setResult] = React.useState<ModelReturnResult | null>(null);
  const compareM = useMutation({ mutationFn: api.compareModel });
  const returnM = useMutation({
    mutationFn: () => api.returnModel(file!, [...keepMine]),
    onSuccess: (done) => {
      setResult(done);
      onDone();
    },
  });
  const preview = compareM.data;

  function close() {
    setFile(null);
    setKeepMine(new Set());
    setResult(null);
    compareM.reset();
    returnM.reset();
    onClose();
  }

  return (
    <Sheet
      open={open}
      onClose={close}
      title="Вернуть с правкой"
      description="Портал сверит файл с выданной версией"
    >
      <div className="flex flex-col gap-4">
        {result ? (
          <Done result={result} onClose={close} />
        ) : (
          <>
            <Field label="Файл проекта" htmlFor="model-return-file">
              <Input
                id="model-return-file"
                type="file"
                accept=".json,application/json"
                onChange={(e) => {
                  const chosen = e.target.files?.[0] ?? null;
                  setFile(chosen);
                  setKeepMine(new Set());
                  compareM.reset();
                  if (chosen) compareM.mutate(chosen);
                }}
              />
            </Field>
            {compareM.isPending && <p className="text-body-sm text-ink-2">Сверяем с выданной версией…</p>}
            {compareM.isError && (
              <Notice tone="danger" title="Файл не принят">
                {compareM.error.message}
              </Notice>
            )}
            {preview && (
              <Comparison
                preview={preview}
                baseVersion={view.base_version}
                keepMine={keepMine}
                onChoose={(id, mine) => {
                  const next = new Set(keepMine);
                  if (mine) next.add(id);
                  else next.delete(id);
                  setKeepMine(next);
                }}
              />
            )}
            {!preview && (
              <p className="text-body-sm text-ink-2">
                Файл не от этого проекта или от другой правки портал не примет и скажет об этом.
              </p>
            )}
            {returnM.isError && (
              <Notice tone="danger" title="Не вернулось">
                {returnM.error.message}
              </Notice>
            )}
            <div className="flex flex-wrap justify-end gap-3">
              <Button variant="secondary" onClick={close}>
                Отмена
              </Button>
              <Button disabled={!preview || returnM.isPending} onClick={() => returnM.mutate()}>
                <Upload aria-hidden="true" />
                Вернуть
              </Button>
            </div>
          </>
        )}
      </div>
    </Sheet>
  );
}

function Comparison({
  preview,
  baseVersion,
  keepMine,
  onChoose,
}: {
  preview: ModelReturnPreview;
  baseVersion: number | null;
  keepMine: Set<string>;
  onChoose: (nodeId: string, mine: boolean) => void;
}) {
  const look = [...preview.furnish, ...preview.finish];
  const conflicts = look.filter((c) => c.conflict);
  const clean = look.filter((c) => !c.conflict);
  const nothing = look.length === 0 && preview.shell.length === 0 && preview.skipped.length === 0;
  return (
    <>
      {preview.portal_changed_since ? (
        <Notice tone="attention" title="Проект менялся, пока был у вас">
          Сейчас в портале версия {preview.project_version}. Ваши правки лягут поверх неё.
        </Notice>
      ) : (
        <p className="text-body-sm text-ink-2">Сравнено с версией {baseVersion}, которую вы брали.</p>
      )}
      {nothing ? (
        <Notice tone="info" title="Изменений нет">
          Файл совпадает с выданной версией. Вернуть его — то же, что снять проект с правки.
        </Notice>
      ) : look.length === 0 && preview.shell.length === 0 ? null : (
        <ul className="flex flex-col rounded-lg border border-line" aria-label="Что войдёт после возврата">
          {conflicts.map((c) => (
            <ConflictRow key={c.node_id} change={c} mine={keepMine.has(c.node_id)} onChoose={onChoose} />
          ))}
          {clean.length > 0 && (
            <Row
              title={conflicts.length ? `Ещё ${changesWord(clean.length)}` : "Мебель, свет, отделка"}
              sub={conflicts.length ? `Не пересекаются с версией ${preview.project_version}` : summary(clean)}
              badge={<Badge variant="ok">Войдут новой версией</Badge>}
            />
          )}
          {preview.shell.length > 0 && (
            <Row
              title="Стены и проёмы"
              sub={summary(preview.shell)}
              badge={<Badge variant="attention">Станут замечаниями</Badge>}
            />
          )}
        </ul>
      )}
      {preview.shell.length > 0 && (
        <Notice tone="attention" title="Размеры в модель не войдут">
          По каждому изменению стен и проёмов откроется замечание «было → станет». Решает ГИП.
        </Notice>
      )}
      {preview.skipped.length > 0 && (
        <Notice tone="attention" title="Свой цвет не войдёт">
          {[...new Set(preview.skipped.map((c) => c.label))].join("; ")}: цвет создан у вас, а редактор не
          кладёт такие цвета в файл. Здесь останется отделка из портала. Чтобы вошла, покрасьте цветом из
          библиотеки редактора.
        </Notice>
      )}
      {look.length > 0 && (
        <p className="text-body-sm text-ink-2">
          После возврата портал заново посчитает ведомость по модели и переснимет черновые фото комнат.
        </p>
      )}
    </>
  );
}

function summary(changes: ModelChange[]): string {
  const shown = changes.slice(0, 4).map((c) => `${c.label} — ${c.detail}`);
  const more = changes.length > 4 ? `, и ещё ${changes.length - 4}` : "";
  return `${changesWord(changes.length)}: ${shown.join("; ")}${more}`;
}

function Row({ title, sub, badge }: { title: string; sub: string; badge: React.ReactNode }) {
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 border-b border-line p-4 last:border-b-0">
      <div className="min-w-0 flex-1">
        <div className="text-label text-ink">{title}</div>
        <div className="text-body-sm text-ink-2">{sub}</div>
      </div>
      {badge}
    </li>
  );
}

function ConflictRow({
  change,
  mine,
  onChoose,
}: {
  change: ModelChange;
  mine: boolean;
  onChoose: (nodeId: string, mine: boolean) => void;
}) {
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 border-b border-line p-4 last:border-b-0">
      <div className="min-w-0 flex-1">
        <div className="text-label text-ink">{change.label}</div>
        <div className="text-body-sm text-ink-2">
          У вас: {change.detail}. В портале: {change.theirs || "изменено"}.
        </div>
      </div>
      <div className="flex gap-2" role="group" aria-label={`Что оставить: ${change.label}`}>
        <Button
          size="sm"
          variant={mine ? "secondary" : "quiet"}
          aria-pressed={mine}
          onClick={() => onChoose(change.node_id, true)}
        >
          Ваше
        </Button>
        <Button
          size="sm"
          variant={mine ? "quiet" : "secondary"}
          aria-pressed={!mine}
          onClick={() => onChoose(change.node_id, false)}
        >
          Из портала
        </Button>
      </div>
    </li>
  );
}

function Done({ result, onClose }: { result: ModelReturnResult; onClose: () => void }) {
  return (
    <>
      <Notice tone="ok" title="Правка вернулась">
        {result.version !== null
          ? `Новая версия проекта: ${result.version}. Вошло: ${changesWord(result.accepted)}.`
          : "В проект ничего не вошло: в портале он остался прежним."}
        {result.issues.length > 0 &&
          ` Открыто замечаний о стенах и проёмах: ${result.issues.length}, решает ГИП.`}
        {result.photos_queued > 0 && " Черновые фото комнат переснимаются."}
      </Notice>
      {result.lost.length > 0 && (
        <Notice tone="attention" title="Не нашлось места">
          {result.lost.join("; ")}: стены или предмета, на котором это стоит, в проекте портала нет.
        </Notice>
      )}
      {result.skipped.length > 0 && (
        <Notice tone="attention" title="Свой цвет не вошёл">
          {result.skipped.join("; ")}: здесь осталась отделка из портала.
        </Notice>
      )}
      {result.issues.length > 0 && (
        <Link to="/issues" className="text-body-sm text-brand underline">
          Открыть замечания
        </Link>
      )}
      <div className="flex justify-end">
        <Button onClick={onClose}>Готово</Button>
      </div>
    </>
  );
}
