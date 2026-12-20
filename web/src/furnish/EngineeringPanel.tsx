// «Инженерия»: the trades' own tools, gathered by trade — the editor's engineering runs
// (drain pipes, traps, fittings, ducts, registers, HVAC units, refrigerant lines) and the
// catalog's devices (sockets, panel, lights, sanitary fixtures, AC units). Everything here is
// Pascal's own: its tool tiles, its tools, its catalog; this panel only groups them so an
// electrician or a plumber finds theirs at once, and can see their trade alone.
import { useScene } from "@pascal-app/core";
import { activateCatalogItem, BuildToolGrid, BuildToolTile, useEditor } from "@pascal-app/editor";
import { resolveCdnUrl, useViewer } from "@pascal-app/viewer";
import { useEffect, useState, useSyncExternalStore } from "react";

import { api } from "@/lib/api";
import type { FurnishTakeoff } from "@/types/api";

import { russianCatalog } from "./catalogRu";
import pascalRu from "./i18n/pascal-ru.json";
import { ITEM_TRADES, LAYERS, type LayerId, type LayerNode, layerOf } from "./layers";
import { layerStore, useHiddenLayers } from "./LayerVisibility";

type TradeId = "electrical" | "sanitary" | "climate";

interface ToolTile {
  /** The editor's structure tool id. */
  tool: string;
  icon: string;
  /** Message id of the tool's name in the editor's own catalog (Russian, pascal-ru.json). */
  label: string;
}

interface Trade {
  id: TradeId;
  title: string;
  who: string;
  tools: ToolTile[];
}

const TRADES: Trade[] = [
  {
    id: "electrical",
    title: "Электрика и свет",
    who: "электрик",
    tools: [],
  },
  {
    id: "sanitary",
    title: "Водопровод и канализация",
    who: "сантехник",
    tools: [
      { tool: "pipe-segment", icon: "/icons/dwv-pipes.webp", label: "editor.actionMenu.structureTools.dwvPipe" },
      { tool: "pipe-trap", icon: "/icons/dwv-pipes.webp", label: "editor.actionMenu.structureTools.trap" },
      { tool: "pipe-fitting", icon: "/icons/duct-fitting.webp", label: "editor.actionMenu.structureTools.pipeFitting" },
    ],
  },
  {
    id: "climate",
    title: "Отопление, вентиляция, кондиционеры",
    who: "климатчик",
    tools: [
      { tool: "hvac-equipment", icon: "/icons/HVAC.webp", label: "editor.actionMenu.structureTools.hvacUnit" },
      { tool: "duct-segment", icon: "/icons/duct.webp", label: "editor.actionMenu.structureTools.duct" },
      { tool: "duct-fitting", icon: "/icons/duct-fitting.webp", label: "editor.actionMenu.structureTools.ductFitting" },
      { tool: "duct-terminal", icon: "/icons/registers.webp", label: "editor.actionMenu.structureTools.register" },
      { tool: "lineset", icon: "/icons/lineset.webp", label: "editor.actionMenu.structureTools.lineset" },
      { tool: "liquid-line", icon: "/icons/lineset.webp", label: "editor.actionMenu.structureTools.liquidLine" },
    ],
  },
];

const MESSAGES = pascalRu as unknown as Record<string, unknown[]>;
function message(id: string): string {
  const parts = MESSAGES[id];
  return Array.isArray(parts) && typeof parts[0] === "string" ? parts[0] : id;
}

/** Who may change the scene (the ГИП): set by the page once the user is known. */
let canEdit = false;
const rightListeners = new Set<() => void>();
export function setEngineeringRights(value: boolean): void {
  canEdit = value;
  for (const l of rightListeners) l();
}
function useCanEdit(): boolean {
  return useSyncExternalStore(
    (l) => {
      rightListeners.add(l);
      return () => void rightListeners.delete(l);
    },
    () => canEdit,
  );
}

/** Hide everything a trade does not need: the plot, the furniture and the other trades. */
export function isolationFor(trade: TradeId): LayerId[] {
  return LAYERS.map((l) => l.id).filter(
    (id) => id === "site" || id === "furniture" || (id !== trade && TRADES.some((t) => t.id === id)),
  );
}

function sameSet(a: ReadonlySet<LayerId>, b: LayerId[]): boolean {
  return a.size === b.length && b.every((id) => a.has(id));
}

function armTool(tool: string): void {
  useViewer.getState().setSelection({ selectedIds: [], zoneId: null });
  const editor = useEditor.getState();
  editor.setPhase("building");
  editor.setTool(tool);
  editor.setMode("build");
}

export function EngineeringPanel() {
  const editable = useCanEdit();
  const hidden = useHiddenLayers();
  const activeTool = useEditor((s) => (s.mode === "build" ? s.tool : null));
  const placingId = useEditor((s) => (s.mode === "build" && s.tool === "item" ? (s.selectedItem?.id ?? null) : null));
  const nodes = useScene((s) => s.nodes) as unknown as Record<string, LayerNode>;
  const counts = new Map<LayerId, number>();
  for (const node of Object.values(nodes)) {
    const layer = layerOf(node);
    if (layer) counts.set(layer, (counts.get(layer) ?? 0) + 1);
  }
  const catalog = russianCatalog();

  return (
    <div className="space-y-4 p-3 text-xs">
      <div className="space-y-1">
        <h3 className="font-semibold text-sm">Инженерия</h3>
        <p className="text-muted-foreground">
          Инструменты по разделам. «Только этот раздел» убирает мебель, участок и другие разделы —
          стены и проёмы остаются для привязки.
          {!editable && " Расставляет ГИП; здесь можно смотреть раздел и ставить замечания."}
        </p>
      </div>
      {TRADES.map((trade) => {
        const isolation = isolationFor(trade.id);
        const isolated = sameSet(hidden, isolation);
        const ids = ITEM_TRADES.find((t) => t.layer === trade.id)?.ids ?? [];
        const devices = catalog.filter((item) => ids.some((id) => item.id === id || item.id.startsWith(`${id}-`)));
        return (
          <section key={trade.id} className="space-y-2" aria-label={trade.title}>
            <div className="flex items-baseline justify-between gap-2">
              <h4 className="font-semibold">
                {trade.title} <span className="font-normal text-muted-foreground">· {counts.get(trade.id) ?? 0} на модели</span>
              </h4>
              <button
                type="button"
                aria-pressed={isolated}
                onClick={() => layerStore.set(isolated ? [] : isolation)}
                className="shrink-0 rounded border border-border px-1.5 py-0.5 hover:bg-accent focus-visible:outline-none focus-visible:ring-2 aria-pressed:bg-accent"
              >
                {isolated ? "Показать всё" : "Только этот раздел"}
              </button>
            </div>
            {trade.tools.length > 0 && (
              <BuildToolGrid columns={3}>
                {trade.tools.map((tile) => (
                  <BuildToolTile
                    key={tile.tool}
                    active={activeTool === tile.tool}
                    disabled={!editable}
                    iconSrc={tile.icon}
                    label={message(tile.label)}
                    title={editable ? `Рисовать: ${message(tile.label)}` : "Расставляет ГИП"}
                    onClick={() => armTool(tile.tool)}
                  />
                ))}
              </BuildToolGrid>
            )}
            <BuildToolGrid columns={3}>
              {devices.map((item) => (
                <BuildToolTile
                  key={item.id}
                  active={placingId === item.id}
                  disabled={!editable}
                  iconSrc={resolveCdnUrl(item.thumbnail as string) || ""}
                  label={item.name}
                  title={editable ? `Поставить: ${item.name}` : "Расставляет ГИП"}
                  onClick={() => activateCatalogItem(item)}
                />
              ))}
            </BuildToolGrid>
            <p className="text-muted-foreground">Для кого: {trade.who}.</p>
          </section>
        );
      })}
      <Takeoff />
    </div>
  );
}

const VARIANT_SLUG = "main";

/** The saved variant's takeoff, summed on the server; the editor saves on its own. */
function Takeoff() {
  const [takeoff, setTakeoff] = useState<FurnishTakeoff | null>(null);
  const [note, setNote] = useState("");
  const load = () =>
    api
      .furnishTakeoff(VARIANT_SLUG)
      .then((t) => {
        setTakeoff(t);
        setNote("");
      })
      .catch(() => setNote("Вариант ещё не сохранён — ведомости нет."));
  useEffect(() => {
    void load();
  }, []);
  const rows = takeoff?.rows.filter((r) => r.trade !== "furniture") ?? [];
  return (
    <section className="space-y-2 border-border border-t pt-3" aria-label="Ведомость инженерии">
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="font-semibold">Ведомость по сохранённому варианту</h4>
        <button
          type="button"
          onClick={() => void load()}
          className="shrink-0 rounded border border-border px-1.5 py-0.5 hover:bg-accent focus-visible:outline-none focus-visible:ring-2"
        >
          Пересчитать
        </button>
      </div>
      {note && <p className="text-muted-foreground">{note}</p>}
      {takeoff && rows.length === 0 && <p className="text-muted-foreground">Инженерии на модели пока нет.</p>}
      {rows.length > 0 && (
        <table className="w-full border-collapse">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="py-1 font-normal">Наименование</th>
              <th className="py-1 text-right font-normal">Кол-во</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={`${row.trade}|${row.name}|${row.spec}`} className="border-border border-t align-top">
                <td className="py-1">
                  {row.name}
                  {row.spec && <span className="block text-muted-foreground">{row.spec}</span>}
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
          <p>
            <a className="underline" href={`/api/furnishing/${VARIANT_SLUG}/takeoff.xlsx`}>
              Скачать ведомость (Excel, черновик)
            </a>
          </p>
          {takeoff.assumptions.map((a) => (
            <p key={a} className="text-muted-foreground">
              {a}
            </p>
          ))}
        </>
      )}
    </section>
  );
}
