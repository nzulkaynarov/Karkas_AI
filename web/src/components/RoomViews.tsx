/**
 * Design and visualisation (plan package 2.9): the views of every room, on the design
 * assignment (the designer hands them in) and on «Модель» (the team sees where they stand,
 * the lead engineer opens them to the client once all are approved), and the room finishes
 * counted from the model.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Eye, EyeOff, Lock, RefreshCw, Upload } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

import {
  Badge,
  Button,
  Dialog,
  Notice,
  Num,
  OriginMark,
  Panel,
  PhotoSlot,
  Progress,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import type { DesignViews, RoomView, TaskDetail, TaskViewSlot } from "@/types/api";

type Pick = File | string;

function Tile({ label, image, marks, children }: { label: string; image: string | null; marks: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <PhotoSlot label="Нет вида">
        {image ? <img src={image} alt={label} className="size-full object-cover" /> : undefined}
      </PhotoSlot>
      <span className="text-label text-ink">{label}</span>
      <div className="flex flex-wrap items-center gap-2">{marks}</div>
      {children}
    </div>
  );
}

/** One view slot on the assignment: the picture handed in, or the one picked to hand in. */
function SlotTile({
  slot,
  pick,
  canSubmit,
  onPick,
}: {
  slot: TaskViewSlot;
  pick: Pick | undefined;
  canSubmit: boolean;
  onPick: (pick: Pick | undefined) => void;
}) {
  const input = React.useRef<HTMLInputElement>(null);
  const [preview, setPreview] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!(pick instanceof File)) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(pick);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [pick]);
  const picked = typeof pick === "string" ? slot.photos.find((p) => p.id === pick)?.image_url : preview;
  const image = picked ?? slot.image_url;

  return (
    <Tile
      label={slot.label}
      image={image}
      marks={
        pick !== undefined ? (
          <Badge variant="info">Новый вид, ещё не сдан</Badge>
        ) : slot.file ? (
          <>
            <Badge variant="info">Ваш вид</Badge>
            <Num>v{slot.version}</Num>
          </>
        ) : (
          <Badge>Нет вида</Badge>
        )
      }
    >
      {canSubmit && (
        <div className="flex flex-col gap-2">
          <input
            ref={input}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="sr-only"
            aria-label={`Свой вид: ${slot.label}`}
            onChange={(e) => onPick(e.target.files?.[0] ?? undefined)}
          />
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" variant="secondary" onClick={() => input.current?.click()}>
              <Upload aria-hidden="true" />
              Загрузить вид
            </Button>
            {pick !== undefined && (
              <Button type="button" size="sm" variant="quiet" onClick={() => onPick(undefined)}>
                Отменить
              </Button>
            )}
          </div>
          {slot.photos.length > 0 && (
            <Select
              className="w-full"
              aria-label={`Фото с модели: ${slot.label}`}
              value={typeof pick === "string" ? pick : ""}
              onChange={(e) => onPick(e.target.value || undefined)}
            >
              <option value="">Фото с модели…</option>
              {slot.photos.map((p) => (
                <option key={p.id} value={p.id}>
                  снято {formatDay(p.at, true)}
                </option>
              ))}
            </Select>
          )}
        </div>
      )}
    </Tile>
  );
}

/** The result of the design assignment: a view of every room, handed in as one version. */
export function RoomViewsResult({ task, onDone }: { task: TaskDetail; onDone: (t: TaskDetail) => void }) {
  const qc = useQueryClient();
  const slotsQ = useQuery({ queryKey: ["task-views", task.id], queryFn: () => api.taskViews(task.id) });
  const [picks, setPicks] = React.useState<Record<string, Pick>>({});
  const submitM = useMutation({
    mutationFn: () => api.submitTaskViews(task.id, picks),
    onSuccess: (t) => {
      setPicks({});
      void qc.invalidateQueries({ queryKey: ["task-views", task.id] });
      void qc.invalidateQueries({ queryKey: ["design-views"] });
      onDone(t);
    },
  });
  const slots = slotsQ.data ?? [];
  const canSubmit = task.can_submit && !task.can_enter_for;
  const ready = slots.filter((s) => s.file || picks[s.key] !== undefined).length;

  if (slotsQ.isError) {
    return (
      <Notice tone="danger" title="Виды не открылись">
        {slotsQ.error.message}
      </Notice>
    );
  }
  if (!slotsQ.data) return <p className="text-body-sm text-ink-2">Загрузка видов…</p>;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge>
          видов {ready} из {slots.length}
        </Badge>
        <span className="text-body-sm text-ink-2">Нужен вид каждой комнаты модели и дома с улицы.</span>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {slots.map((slot) => (
          <SlotTile
            key={slot.key}
            slot={slot}
            pick={picks[slot.key]}
            canSubmit={canSubmit}
            onPick={(pick) =>
              setPicks((prev) => {
                const next = { ...prev };
                if (pick === undefined) delete next[slot.key];
                else next[slot.key] = pick;
                return next;
              })
            }
          />
        ))}
      </div>
      {canSubmit && (
        <div className="flex flex-col gap-3 rounded-md bg-sunken p-4">
          <p className="text-body-sm text-ink-2">
            Свой вид — картинкой, или фото с модели: его снимают в «Модель» → «Фото». Вид, который не меняете, перейдёт
            в новую версию как есть.
          </p>
          {submitM.isError && (
            <Notice tone="danger" title="Виды не сданы">
              {submitM.error.message}
            </Notice>
          )}
          <div className="flex flex-wrap gap-3">
            <Button asChild variant="secondary" size="sm">
              <Link to="/model?tab=photos">
                <Camera aria-hidden="true" />
                Снять вид с модели
              </Link>
            </Button>
            <span className="flex-1" />
            <Button
              disabled={Object.keys(picks).length === 0}
              loading={submitM.isPending}
              onClick={() => submitM.mutate()}
            >
              Сдать на проверку
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function viewMarks(v: RoomView): React.ReactNode {
  return (
    <>
      {v.state === "approved" && <OriginMark kind="human">Утверждён</OriginMark>}
      {v.state === "review" && <Badge variant="attention">На проверке</Badge>}
      {v.state === "none" && <Badge>Нет вида</Badge>}
      {v.outdated && (
        <Badge variant="attention">
          <RefreshCw aria-hidden="true" />
          Устарел
        </Badge>
      )}
      {v.version !== null && <Num>v{v.version}</Num>}
    </>
  );
}

/** «Модель» → «Виды»: every room's view and whether the client may see them. */
export function ViewsBoard() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const viewsQ = useQuery({ queryKey: ["design-views"], queryFn: () => api.designViews() });
  const [confirm, setConfirm] = React.useState<"show" | "close" | null>(null);
  const onDone = (v: DesignViews) => {
    qc.setQueryData(["design-views"], v);
    setConfirm(null);
  };
  const showM = useMutation({ mutationFn: () => api.showViewsToClient(), onSuccess: onDone });
  const closeM = useMutation({ mutationFn: () => api.closeViewsShowing(), onSuccess: onDone });
  const v = viewsQ.data;

  if (viewsQ.isError) {
    return (
      <Notice tone="danger" title="Виды не открылись">
        {viewsQ.error.message}
      </Notice>
    );
  }
  if (!v) return <p className="text-body-sm text-ink-2">Загрузка…</p>;

  if (!hasRole(user, "foreman")) {
    return v.items.length === 0 ? (
      <Notice tone="info" title="Виды комнат готовятся">
        Здесь появятся виды всех комнат, когда их утвердит ведущий объекта.
      </Notice>
    ) : (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {v.items.map((i) => (
          <Tile key={i.key} label={i.label} image={i.image_url} marks={<OriginMark kind="human">Утверждён</OriginMark>} />
        ))}
      </div>
    );
  }

  const outdated = v.items.filter((i) => i.outdated);
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
      <Panel
        title="Виды"
        meta={
          v.made_by && v.task_title ? (
            <span className="text-body-sm text-ink-2">
              {v.made_by} · задание «{v.task_title}»
            </span>
          ) : undefined
        }
        action={
          v.task_id !== null ? (
            <Button asChild variant="quiet" size="sm">
              <Link to={`/tasks/${v.task_id}`}>Открыть задание</Link>
            </Button>
          ) : undefined
        }
      >
        {v.task_id === null ? (
          <Notice tone="info" title="Задание на виды ещё не выдано">
            Виды комнат делает раздел «Дизайн и визуализация» по заданию из шаблона объекта: его выдаёт ведущий объекта в «Заданиях».
          </Notice>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {v.items.map((i) => (
              <Tile key={i.key} label={i.label} image={i.image_url} marks={viewMarks(i)} />
            ))}
          </div>
        )}
      </Panel>
      <div className="flex min-w-0 flex-col gap-6">
        <Panel title="Готовность к показу">
          <Progress
            value={v.total ? (100 * v.approved) / v.total : 0}
            label={`Утверждено видов: ${v.approved} из ${v.total}`}
          />
          {v.shown ? (
            <Notice tone="ok" title="Заказчик видит утверждённые виды">
              Показ открыл {v.shown_by}, {formatDay(v.shown_at!, true)}.
            </Notice>
          ) : (
            <p className="text-body-sm text-ink-2">
              Показ заказчику откроется, когда утверждены виды всех комнат и дома с улицы.
            </p>
          )}
          {v.can_change &&
            (v.shown ? (
              <div>
                <Button variant="secondary" onClick={() => setConfirm("close")}>
                  <EyeOff aria-hidden="true" />
                  Закрыть показ
                </Button>
              </div>
            ) : (
              <div>
                <Button disabled={!v.can_show} onClick={() => setConfirm("show")}>
                  {v.can_show ? <Eye aria-hidden="true" /> : <Lock aria-hidden="true" />}
                  Показать заказчику
                </Button>
              </div>
            ))}
        </Panel>
        {outdated.length > 0 && (
          <Panel title="Что устарело">
            <p className="text-body-sm text-ink">
              Сделаны по прежней версии модели: {outdated.map((i) => `«${i.label}»`).join(", ")}. Новые виды сдаются в
              задании.
            </p>
          </Panel>
        )}
      </div>
      <Dialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        title={confirm === "show" ? "Показать виды заказчику?" : "Закрыть показ заказчику?"}
        description={
          confirm === "show"
            ? `Заказчик увидит утверждённые виды: ${v.total}. Версии на проверке он не видит.`
            : "Заказчик перестанет видеть виды комнат, пока показ не откроют снова."
        }
      >
        <div className="flex flex-col gap-4">
          {(showM.isError || closeM.isError) && (
            <Notice tone="danger" title="Не получилось">
              {(showM.error ?? closeM.error)?.message}
            </Notice>
          )}
          <div className="flex flex-wrap justify-end gap-3">
            <Button variant="secondary" onClick={() => setConfirm(null)}>
              Отмена
            </Button>
            <Button
              loading={showM.isPending || closeM.isPending}
              onClick={() => (confirm === "show" ? showM.mutate() : closeM.mutate())}
            >
              {confirm === "show" ? "Показать" : "Закрыть показ"}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}

const AREA = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** «Модель» → «Материалы»: room finishes and their areas, counted from the model's rooms. */
export function MaterialsBoard() {
  const materialsQ = useQuery({ queryKey: ["design-materials"], queryFn: () => api.designMaterials() });
  const m = materialsQ.data;
  if (materialsQ.isError) {
    return (
      <Notice tone="danger" title="Материалы не открылись">
        {materialsQ.error.message}
      </Notice>
    );
  }
  if (!m) return <p className="text-body-sm text-ink-2">Загрузка…</p>;
  return (
    <Panel title="Материалы отделки" meta={<OriginMark kind="code">Количество из модели</OriginMark>}>
      <p className="text-body-sm text-ink-2">
        Отделку пола, стен и потолка задают у комнаты в редакторе модели; площади считаются по комнатам, стены — за вычетом
        окон и дверей.
      </p>
      {m.rooms_without_finish.length > 0 && (
        <Notice tone="attention" title={`Отделка выбрана не везде: ${m.rooms_without_finish.length} из ${m.rooms}`}>
          {m.rooms_without_finish.join(", ")}.
        </Notice>
      )}
      <Table className="min-w-140">
        <THead>
          <TR>
            <TH>Материал</TH>
            <TH>Поверхность</TH>
            <TH>Где</TH>
            <TH className="text-right">Площадь</TH>
          </TR>
        </THead>
        <TBody>
          {m.rows.map((r) => (
            <TR key={`${r.surface}-${r.finish}`}>
              <TD>{r.chosen ? r.finish : <Badge variant="attention">Не выбрана</Badge>}</TD>
              <TD>{r.surface}</TD>
              <TD className="text-ink-2">{r.rooms.join(", ")}</TD>
              <TD className="text-right">
                <Num>{AREA.format(r.area_m2)} м²</Num>
              </TD>
            </TR>
          ))}
        </TBody>
      </Table>
    </Panel>
  );
}
