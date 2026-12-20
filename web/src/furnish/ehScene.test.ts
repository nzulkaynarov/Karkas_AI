import { describe, expect, it } from "vitest";

import { adaptEhScene, addPassages, addSpawn, alongWall, applyPlates, keepLevels, type SceneGraphLike } from "./ehScene";
import { rectangleCorners } from "./ifcPlates";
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

  it("puts slabs and ceilings back from the IFC rectangles, relative to the level", () => {
    const s = scene();
    // As the converter reads them: one rectangle each, centred on the origin.
    Object.assign(s.nodes.level, { name: "EH_E1", height: 3.25, metadata: { elevation: 0.5 } });
    const square = rectangleCorners(0, 0, 2, 2);
    s.nodes.slab = { id: "slab", type: "slab", name: "EH_E1_Slab_01", parentId: "level", polygon: square };
    s.nodes.attic = { id: "attic", type: "slab", name: "EH_E1_Slab_02", parentId: "level", polygon: square };
    s.nodes.ceil = { id: "ceil", type: "ceiling", name: "EH_E1_Ceiling_01", parentId: "level", polygon: square };
    s.nodes.lost = { id: "lost", type: "ceiling", name: "EH_E1_Ceiling_09", parentId: "level", polygon: square };
    s.nodes.level.children = ["wall_a", "slab", "attic", "ceil", "lost"];
    const room = rectangleCorners(15.89, 2.4945, 4.312, 4.149);
    const hall = rectangleCorners(17.363, 5.603, 1.366, 1.828);

    const report = applyPlates(s, [
      // floor build-up: the same rectangle in layers
      {
        name: "EH_E1_Slab_01",
        skipped: 0,
        parts: [
          { polygon: room, zMin: 0.2, zMax: 0.35 },
          { polygon: room, zMin: 0.45, zMax: 0.5 },
        ],
      },
      { name: "EH_E1_Slab_02", skipped: 0, parts: [{ polygon: room, zMin: 3.53, zMax: 3.75 }] },
      {
        name: "EH_E1_Ceiling_01",
        skipped: 0,
        parts: [
          { polygon: room, zMin: 3.2, zMax: 3.2125 },
          { polygon: hall, zMin: 3.2, zMax: 3.2125 },
        ],
      },
    ]);

    expect(report).toEqual({ placed: 3, dropped: ["EH_E1_Ceiling_09"], aboveLevel: ["EH_E1_Slab_02"] });
    expect(s.nodes.slab_1).toMatchObject({
      type: "slab",
      elevation: 0,
      thickness: 0.3,
      polygon: [
        [13.734, -0.42],
        [18.046, -0.42],
        [18.046, -4.569],
        [13.734, -4.569],
      ],
    });
    expect(s.nodes.ceil_1).toMatchObject({ type: "ceiling", height: 2.7 });
    expect(s.nodes.ceil_2.polygon).toEqual([
      [16.68, -4.689],
      [18.046, -4.689],
      [18.046, -6.517],
      [16.68, -6.517],
    ]);
    expect(s.nodes.level.children).toEqual(["wall_a", "slab_1", "ceil_1", "ceil_2"]);
    for (const gone of ["slab", "attic", "ceil", "lost"]) expect(s.nodes[gone]).toBeUndefined();
  });

  it("turns a rectangle profile by its direction", () => {
    expect(rectangleCorners(0, 0, 4, 2, 0, 1).map((p) => p.map((v) => Math.round(v * 1000) / 1000))).toEqual([
      [1, -2],
      [1, 2],
      [-1, 2],
      [-1, -2],
    ]);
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

describe("addPassages", () => {
  const record = (over: Partial<EhOpeningItem>): EhOpeningItem => ({
    record_id: "EH_E1_Wall_05_Opening_01",
    element_name: null,
    mark: "ПР-05",
    wall_id: "EH_E1_Wall_05",
    room_nums: [],
    fill_kind: "нет",
    offset_mm: 4536,
    width_mm: 1152,
    height_mm: 2220,
    sill_mm: 0,
    status: "замер",
    source: "",
    note: "",
    ...over,
  });

  function withPassageWall(): SceneGraphLike {
    const s = scene();
    s.nodes.wall_5 = {
      id: "wall_5",
      type: "wall",
      name: "EH_E1_Wall_05",
      parentId: "level",
      start: [18.256, -0.42],
      end: [18.256, -9.948],
      children: [],
    };
    s.nodes.door = { id: "door", type: "door", name: "EH_E1_Door_05", openingKind: "door", handle: true };
    return s;
  }
  const plan = {
    openings: [],
    passages: [{ name: "EH_E1_Wall_05_Opening_01", kind: "IfcOpeningElement", wall: "EH_E1_Wall_05", bbox: [18041, 4956, 18471, 6108] as [number, number, number, number] }],
    opening_records: [record({})],
  };

  it("cuts an arch with no door into its wall as the editor's passage", () => {
    const s = withPassageWall();
    expect(addPassages(s, plan)).toEqual(["EH_E1_Wall_05_Opening_01"]);
    const node = s.nodes.door_eh_eh_e1_wall_05_opening_01;
    expect(node).toMatchObject({ type: "door", openingKind: "opening", wallId: "wall_5", parentId: "wall_5", handle: false, width: 1.152, height: 2.22 });
    // centre of the plan box, measured along the wall from its start: 5.532 - 0.42
    expect((node.position as number[])[0]).toBeCloseTo(5.112, 3);
    expect((node.position as number[])[1]).toBeCloseTo(1.11, 3);
    expect(s.nodes.wall_5.children).toContain(node.id);
  });

  it("adds a passage once, so saved variants can be upgraded on load", () => {
    const s = withPassageWall();
    addPassages(s, plan);
    expect(addPassages(s, plan)).toEqual([]);
  });
});

