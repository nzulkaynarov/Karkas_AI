// «Замечания»: put a pin on a wall, an item or a floor in 3D and say what is wrong. The pin
// becomes an issue in the portal's tracker (the same card, ball and statuses), with the view
// it was seen from and a frame of it attached. Clicks come from the editor's own node events.
import { emitter, sceneRegistry, useScene } from "@pascal-app/core";
import { MapPin, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { api } from "@/lib/api";
import type { Vec3 } from "@/types/api";

import { captureFrame, cameraOfShot } from "./capture";
import { pinnedIssues, pinStore, STATUS_COLOR, STATUS_LABEL, usePins } from "./issuePins";
import { type PickedNode, placeName, type RoomShape } from "./placeName";
import { flyTo } from "./viewState";

const FRAME = { w: 1280, h: 720 };

interface Picked {
  node: PickedNode & { id: string };
  point: Vec3;
  place: string;
}

interface ZoneNode {
  type: string;
  name?: string;
  parentId?: string;
  polygon?: [number, number][];
}

/** Rooms with their outline in the level's own frame, and the level object to convert into it. */
function useRooms(): { rooms: (RoomShape & { levelId?: string })[] } {
  const nodes = useScene((s) => s.nodes) as unknown as Record<string, ZoneNode>;
  const rooms = useMemo(
    () =>
      Object.values(nodes)
        .filter((n) => n.type === "zone" && n.polygon && n.name)
        .map((n) => ({ name: n.name as string, polygon: n.polygon as [number, number][], levelId: n.parentId })),
    [nodes],
  );
  return { rooms };
}

function localPoint(point: Vec3, levelId: string | undefined): { x: number; z: number } | null {
  const level = levelId ? sceneRegistry.nodes.get(levelId) : undefined;
  if (!level) return { x: point[0], z: point[2] };
  const v = level.position.clone().set(point[0], point[1], point[2]);
  level.worldToLocal(v);
  return { x: v.x, z: v.z };
}

export async function refreshPins(): Promise<void> {
  const issues = await api.listIssues({});
  pinStore.update({ issues });
}

export function IssuesPanel() {
  const { issues, selectedId, picking, canCreate } = usePins();
  const { rooms } = useRooms();
  const [picked, setPicked] = useState<Picked | null>(null);
  const [title, setTitle] = useState("");
  const [details, setDetails] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void refreshPins().catch(() => setNote("Список замечаний не загрузился."));
  }, []);

  // While picking: the next click on any element in the scene places the pin.
  useEffect(() => {
    if (!picking) return;
    const onEvent = (type: string, event: unknown) => {
      if (!type.endsWith(":click")) return;
      const e = event as { node?: PickedNode & { id: string }; position?: Vec3 };
      if (!e?.node || !e.position) return;
      const levelId = rooms[0]?.levelId;
      const place = placeName(e.node, localPoint(e.position, levelId), rooms);
      setPicked({ node: e.node, point: e.position, place });
      pinStore.update({ picking: false });
    };
    const onKey = (k: KeyboardEvent) => {
      if (k.key === "Escape") pinStore.update({ picking: false });
    };
    emitter.on("*", onEvent as never);
    window.addEventListener("keydown", onKey);
    return () => {
      emitter.off("*", onEvent as never);
      window.removeEventListener("keydown", onKey);
    };
  }, [picking, rooms]);

  const pinned = pinnedIssues(issues);
  const selected = pinned.find((i) => i.id === selectedId) ?? null;

  async function submit() {
    if (!picked || !title.trim()) return;
    setBusy(true);
    setNote("Снимаю вид…");
    try {
      const frame = await captureFrame(FRAME);
      setNote("Отправляю…");
      const issue = await api.createIssue({
        title: title.trim(),
        description: [details.trim(), `Место: ${picked.place} (метка на модели «Обставить»).`].filter(Boolean).join("\n\n"),
        location: {
          scene: {
            point: picked.point,
            camera: cameraOfShot(frame.shot),
            targets: [{ id: picked.node.id, type: picked.node.type, name: picked.place }],
            variant: "main",
          },
        },
        files: [new File([frame.blob], "vid.png", { type: "image/png" })],
        clientId: crypto.randomUUID(),
      });
      setPicked(null);
      setTitle("");
      setDetails("");
      setNote(`Замечание ${issue.number} отправлено ГИПу.`);
      await refreshPins();
      pinStore.update({ selectedId: issue.id });
    } catch (exc) {
      setNote(`Не отправлено: ${exc instanceof Error ? exc.message : String(exc)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3 p-3 text-xs">
      <div className="space-y-1">
        <h3 className="font-semibold text-sm">Замечания на модели</h3>
        <p className="text-muted-foreground">
          Метка ставится прямо на место: на стену, предмет или пол. Замечание попадает в общий список
          замечаний портала — с видом, откуда его увидели.
        </p>
      </div>

      {canCreate && !picked && (
        <button
          type="button"
          aria-pressed={picking}
          onClick={() => pinStore.update({ picking: !picking })}
          className="inline-flex items-center gap-1.5 rounded-md bg-foreground px-2.5 py-1.5 font-medium text-background hover:opacity-90 focus-visible:outline-none focus-visible:ring-2"
        >
          <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
          {picking ? "Щёлкните по месту в 3D… (Esc — отмена)" : "Поставить метку"}
        </button>
      )}

      {picked && (
        <form
          className="space-y-2 rounded-md border border-border p-2"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <div className="flex items-start justify-between gap-2">
            <p>
              <span className="text-muted-foreground">Место: </span>
              <span className="font-medium">{picked.place}</span>
            </p>
            <button type="button" aria-label="Отменить метку" onClick={() => setPicked(null)}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <label className="block space-y-1">
            <span>Что не так?</span>
            <input
              required
              maxLength={160}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Например: розетку перенести на 30 см левее"
              className="w-full rounded border border-border bg-background px-2 py-1"
            />
          </label>
          <label className="block space-y-1">
            <span>Подробности (если нужно)</span>
            <textarea
              rows={3}
              value={details}
              onChange={(e) => setDetails(e.target.value)}
              className="w-full rounded border border-border bg-background px-2 py-1"
            />
          </label>
          <button
            type="submit"
            disabled={busy || !title.trim()}
            className="rounded-md bg-foreground px-2.5 py-1.5 font-medium text-background disabled:opacity-50"
          >
            Отправить замечание
          </button>
        </form>
      )}
      {note && <p role="status">{note}</p>}

      {pinned.length > 0 ? (
        <ul className="space-y-1" aria-label="Замечания с метками">
          {pinned.map((issue) => (
            <li key={issue.id}>
              <button
                type="button"
                onClick={() => {
                  pinStore.update({ selectedId: issue.id });
                  if (issue.location.scene) flyTo(issue.location.scene.camera);
                }}
                className="flex w-full items-start gap-2 rounded-md p-1.5 text-left hover:bg-accent aria-pressed:bg-accent"
                aria-pressed={issue.id === selectedId}
              >
                <span
                  className="mt-0.5 inline-block h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{ background: STATUS_COLOR[issue.status] }}
                  aria-hidden="true"
                />
                <span className="flex-1">
                  <span className="font-medium">{issue.number}</span> {issue.title}
                  <span className="block text-muted-foreground">
                    {issue.location.scene?.targets[0]?.name ?? ""} · {STATUS_LABEL[issue.status]}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-muted-foreground">Меток пока нет.</p>
      )}

      {selected && (
        <p>
          <a className="underline" href={`/issues/${selected.id}`} target="_blank" rel="noreferrer">
            Открыть карточку {selected.number}
          </a>{" "}
          — переписка, фото, решение.
        </p>
      )}
    </div>
  );
}
