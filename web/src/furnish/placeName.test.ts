import { describe, expect, it } from "vitest";

import { insidePolygon, placeName, thingName } from "./placeName";

const kitchen = { name: "Кухня", polygon: [[0, 0], [4, 0], [4, 3], [0, 3]] as [number, number][] };

describe("placeName", () => {
  it("names catalog items in Russian, user copies included", () => {
    expect(thingName({ type: "item", asset: { id: "toilet", name: "Toilet" } })).toBe("унитаз");
    expect(thingName({ type: "item", asset: { id: "bathtub-ab12cd34", name: "Bathtub" } })).toBe("ванна");
    expect(thingName({ type: "item", asset: { id: "power-outlet-moa09g0o" } })).toBe("розетка");
  });

  it("names IFC elements by their type", () => {
    expect(thingName({ type: "imported-mesh", metadata: { ifcType: "IfcWallStandardCase" } })).toBe("стена");
    expect(thingName({ type: "wall" })).toBe("стена");
  });

  it("puts the room first when the point is inside it", () => {
    expect(insidePolygon(1, 1, kitchen.polygon)).toBe(true);
    expect(insidePolygon(5, 1, kitchen.polygon)).toBe(false);
    expect(placeName({ type: "wall" }, { x: 1, z: 1 }, [kitchen])).toBe("Кухня · стена");
    expect(placeName({ type: "wall" }, { x: 9, z: 9 }, [kitchen])).toBe("Стена");
  });
});
