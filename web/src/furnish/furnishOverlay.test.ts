import { describe, expect, it } from "vitest";

import type { SceneGraphLike } from "./ehScene";
import { applyOverlay, extractOverlay, mergeUnplaced } from "./furnishOverlay";

/** A house as one server build names it; another build gives the same names new ids. */
function house(suffix: string, withWall = true): SceneGraphLike {
  const nodes: SceneGraphLike["nodes"] = {
    [`level_${suffix}`]: { id: `level_${suffix}`, type: "level", name: "EH_E1", children: withWall ? [`wall_${suffix}`] : [] },
  };
  if (withWall) {
    nodes[`wall_${suffix}`] = { id: `wall_${suffix}`, type: "wall", name: "EH_E1_Wall_05", parentId: `level_${suffix}`, children: [] };
  }
  return { rootNodeIds: [`level_${suffix}`], nodes };
}

function furnished(): SceneGraphLike {
  const scene = house("a");
  scene.nodes.sofa = { id: "sofa", type: "item", parentId: "level_a", asset: { id: "sofa", name: "Диван" }, children: ["books"] };
  scene.nodes.books = { id: "books", type: "item", parentId: "sofa", asset: { id: "books", name: "Книги" } };
  scene.nodes.socket = { id: "socket", type: "item", parentId: "wall_a", wallId: "wall_a", asset: { id: "power-outlet", name: "Розетка" } };
  (scene.nodes.level_a.children as string[]).push("sofa");
  (scene.nodes.wall_a.children as string[]).push("socket");
  return scene;
}

describe("furnish overlay", () => {
  it("keeps only the items, with the IFC names of what they hang on", () => {
    const overlay = extractOverlay(furnished());
    expect(Object.keys(overlay.nodes).sort()).toEqual(["books", "socket", "sofa"]);
    expect(overlay.anchors).toEqual({
      level_a: { type: "level", name: "EH_E1" },
      wall_a: { type: "wall", name: "EH_E1_Wall_05" },
    });
  });

  it("lays the items on a rebuilt house by name, whatever its new ids", () => {
    const rebuilt = house("b");
    const report = applyOverlay(rebuilt, extractOverlay(furnished()));
    expect(report.placed).toBe(3);
    expect(report.unplacedNames).toEqual([]);
    expect(rebuilt.nodes.socket).toMatchObject({ parentId: "wall_b", wallId: "wall_b" });
    expect(rebuilt.nodes.sofa.parentId).toBe("level_b");
    expect(rebuilt.nodes.books.parentId).toBe("sofa");
    expect(rebuilt.nodes.wall_b.children).toContain("socket");
    expect(rebuilt.nodes.level_b.children).toContain("sofa");
  });

  it("keeps an item whose wall is gone for the next save instead of losing it", () => {
    const rebuilt = house("c", false);
    const report = applyOverlay(rebuilt, extractOverlay(furnished()));
    expect(report.placed).toBe(2);
    expect(report.unplacedNames).toEqual(["Розетка"]);
    expect(rebuilt.nodes.socket).toBeUndefined();
    const saved = mergeUnplaced(extractOverlay(rebuilt), report.unplaced);
    expect(Object.keys(saved.nodes).sort()).toEqual(["books", "socket", "sofa"]);
    expect(saved.anchors.wall_a).toEqual({ type: "wall", name: "EH_E1_Wall_05" });
  });
});
