import { describe, expect, it } from "vitest";

import { adaptEhScene, addSpawn, alongWall, dropKinds, keepLevels, type SceneGraphLike } from "./ehScene";
import type { EhOpeningItem } from "@/types/api";

const LAYERS = [{ thickness: 0.02 }, { thickness: 0.38 }, { thickness: 0.02 }];

function scene(): SceneGraphLike {
  return {
    rootNodeIds: ["level"],
    nodes: {
      level: { id: "level", type: "level", children: ["wall_a", "imesh_p5"] },
      // As the converter reads it: thickness = first layer.
      wall_a: {
        id: "wall_a",
        type: "wall",
        name: "EH_E1_Wall_01",
        parentId: "level",
        thickness: 0.02,
        start: [13.524, -0.21],
        end: [25.965, -0.21],
        children: ["win"],
        metadata: { materialLayers: LAYERS },
      },
      // Identity placement in the IFC: the converter puts the window near the wall start.
      win: {
        id: "win",
        type: "window",
        name: "EH_E1_Window_01",
        parentId: "wall_a",
        wallId: "wall_a",
        width: 1.145,
        height: 1.475,
        position: [0.3625, 0.7375, 0],
      },
      imesh_p5: {
        id: "imesh_p5",
        type: "imported-mesh",
        name: "EH_E1_Partition_05",
        parentId: "level",
        metadata: { ifcType: "IFCWALL", materialLayers: [{ thickness: 0.0125 }, { thickness: 0.095 }, { thickness: 0.0125 }] },
        position: [0, 0, 0],
        primitives: [{ positions: [16.56, 0, -6.517, 16.68, 3.03, -4.689, 16.56, 3.03, -4.689] }],
      },
    },
  };
}

const RECORD = { element_name: "EH_E1_Window_01", sill_mm: 900 } as EhOpeningItem;

describe("adaptEhScene", () => {
  it("measures along the wall from its start", () => {
    expect(alongWall([0, 0], [10, 0], [3, 5])).toBe(3);
    expect(alongWall([0, 0], [0, -4], [1, -1])).toBe(1);
  });

  it("sets wall thickness from all layers, places openings by the plan and turns wall meshes into walls", () => {
    const s = scene();
    const report = adaptEhScene(s, {
      openings: [{ name: "EH_E1_Window_01", kind: "IfcWindow", bbox: [14427, 175, 15572, 245] }],
      opening_records: [RECORD],
    });

    expect(s.nodes.wall_a.thickness).toBe(0.42);
    expect(s.nodes.win.position).toEqual([1.4755, 1.6375, 0]); // sill 900 + half height

    const p5 = s.nodes.wall_eh_eh_e1_partition_05;
    expect(p5).toMatchObject({ type: "wall", thickness: 0.12, start: [16.62, -4.689], end: [16.62, -6.517], height: 3.03 });
    expect(s.nodes.imesh_p5).toBeUndefined();
    expect(s.nodes.level.children).toEqual(["wall_a", "wall_eh_eh_e1_partition_05"]);
    expect(report).toEqual({
      wallsThickness: 1,
      openingsPlaced: 1,
      openingsUnmatched: [],
      meshesToWalls: ["EH_E1_Partition_05"],
    });
  });

  it("leaves an opening it cannot find in the plan and reports it", () => {
    const s = scene();
    const report = adaptEhScene(s, { openings: [], opening_records: [] });
    expect(s.nodes.win.position).toEqual([0.3625, 0.7375, 0]);
    expect(report.openingsUnmatched).toEqual(["EH_E1_Window_01"]);
  });

  it("keeps only the furnished level with everything under it", () => {
    const s = scene();
    s.nodes.building = { id: "building", type: "building", children: ["level", "f0"] };
    s.nodes.level.name = "EH_E1";
    s.nodes.level.parentId = "building";
    s.nodes.f0 = { id: "f0", type: "level", name: "EH_F0", parentId: "building", children: ["footing"] };
    s.nodes.footing = { id: "footing", type: "imported-mesh", parentId: "f0" };
    expect(keepLevels(s, ["EH_E1"])).toEqual(["EH_F0"]);
    expect(s.nodes.f0).toBeUndefined();
    expect(s.nodes.footing).toBeUndefined();
    expect(s.nodes.building.children).toEqual(["level"]);
    expect(s.nodes.wall_a).toBeDefined();
  });

  it("drops slabs and ceilings the converter misplaces", () => {
    const s = scene();
    s.nodes.slab = { id: "slab", type: "slab", name: "EH_E1_Slab_01", parentId: "level" };
    s.nodes.level.children = [...(s.nodes.level.children ?? []), "slab"];
    expect(dropKinds(s, ["slab", "ceiling"])).toEqual(["EH_E1_Slab_01"]);
    expect(s.nodes.slab).toBeUndefined();
    expect(s.nodes.level.children).toEqual(["wall_a", "imesh_p5"]);
  });

  it("starts the walkthrough in the middle of a room, once", () => {
    const s = scene();
    s.nodes.zone = {
      id: "zone",
      type: "zone",
      name: "Гостиная-столовая",
      parentId: "level",
      polygon: [
        [18.466, -0.42],
        [22.858, -0.42],
        [22.858, -9.948],
        [18.466, -9.948],
      ],
    };
    expect(addSpawn(s, "Гостиная-столовая")).toBe("spawn_eh_entry");
    expect(s.nodes.spawn_eh_entry).toMatchObject({ type: "spawn", parentId: "level", position: [20.662, 0, -5.184] });
    expect(s.nodes.level.children).toContain("spawn_eh_entry");
    expect(addSpawn(s, "Гостиная-столовая")).toBeNull();
    expect(addSpawn(s, "Нет такой")).toBeNull();
  });
});
