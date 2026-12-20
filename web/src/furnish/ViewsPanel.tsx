// «Виды»: save what is on screen — camera, layers, walls, section cut — under a name, and
// return to it with one click. Shared by the team: «Ванная — для сантехника».
import { Bookmark, Trash2 } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";

import { api } from "@/lib/api";
import type { FurnishView } from "@/types/api";

import { captureFrame, cameraOfShot } from "./capture";
import { applyViewSettings, currentViewSettings } from "./viewState";

const THUMB = { w: 480, h: 270 };

/** Who may save views (ГИП, прораб): set by the page once the user is known. */
let canSaveViews = false;
let myName = "";
let myRole = "";
const roleListeners = new Set<() => void>();
export function setViewRights(canSave: boolean, name: string, role: string): void {
  canSaveViews = canSave;
  myName = name;
  myRole = role;
  for (const l of roleListeners) l();
}
const useCanSave = () =>
  useSyncExternalStore(
    (l) => {
      roleListeners.add(l);
      return () => void roleListeners.delete(l);
    },
    () => canSaveViews,
  );

export function ViewsPanel() {
  const canSave = useCanSave();
  const [views, setViews] = useState<FurnishView[]>([]);
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const reload = () =>
    api
      .furnishViews()
      .then(setViews)
      .catch(() => setNote("Виды не загрузились."));
  useEffect(() => {
    void reload();
  }, []);

  async function save() {
    if (!name.trim()) return;
    setBusy(true);
    setNote("Сохраняю вид…");
    try {
      const frame = await captureFrame(THUMB);
      const view = await api.saveFurnishView(name.trim(), currentViewSettings(cameraOfShot(frame.shot)), frame.blob);
      setName("");
      setNote(`Вид «${view.name}» сохранён.`);
      await reload();
    } catch (exc) {
      setNote(`Не сохранено: ${exc instanceof Error ? exc.message : String(exc)}`);
    } finally {
      setBusy(false);
    }
  }

  async function remove(view: FurnishView) {
    if (!window.confirm(`Удалить вид «${view.name}»?`)) return;
    try {
      await api.deleteFurnishView(view.id);
      await reload();
    } catch (exc) {
      setNote(`Не удалено: ${exc instanceof Error ? exc.message : String(exc)}`);
    }
  }

  return (
    <div className="space-y-3 p-3 text-xs">
      <div className="space-y-1">
        <h3 className="font-semibold text-sm">Виды</h3>
        <p className="text-muted-foreground">
          Вид запоминает камеру, скрытые слои, стены и сечение. Щелчок по виду — вернуться к нему.
        </p>
      </div>
      {canSave && (
        <form
          className="flex gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <label className="flex-1">
            <span className="sr-only">Название вида</span>
            <input
              value={name}
              maxLength={80}
              onChange={(e) => setName(e.target.value)}
              placeholder="Например: Ванная — для сантехника"
              className="w-full rounded border border-border bg-background px-2 py-1"
            />
          </label>
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="inline-flex items-center gap-1 rounded-md bg-foreground px-2 py-1 font-medium text-background disabled:opacity-50"
          >
            <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
            Сохранить
          </button>
        </form>
      )}
      {note && <p role="status">{note}</p>}
      {views.length === 0 ? (
        <p className="text-muted-foreground">Сохранённых видов пока нет.</p>
      ) : (
        <ul className="grid grid-cols-2 gap-2" aria-label="Сохранённые виды">
          {views.map((view) => (
            <li key={view.id} className="group relative overflow-hidden rounded-md border border-border">
              <button type="button" onClick={() => applyViewSettings(view.settings)} className="block w-full text-left">
                {view.has_thumbnail ? (
                  <img
                    src={`/api/furnish-views/${view.id}/thumbnail.png`}
                    alt=""
                    className="aspect-video w-full object-cover"
                  />
                ) : (
                  <div className="aspect-video w-full bg-muted" />
                )}
                <span className="block truncate px-1.5 py-1 font-medium">{view.name}</span>
                <span className="block truncate px-1.5 pb-1 text-muted-foreground">{view.created_by}</span>
              </button>
              {(myRole === "gip" || view.created_by === myName) && canSave && (
                <button
                  type="button"
                  aria-label={`Удалить вид «${view.name}»`}
                  onClick={() => void remove(view)}
                  className="absolute top-1 right-1 rounded bg-background/80 p-1 opacity-0 focus-visible:opacity-100 group-hover:opacity-100"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
