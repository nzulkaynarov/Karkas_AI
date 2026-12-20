import { describe, expect, it } from "vitest";

import { hiddenNodeIds, itemLayer, layerCounts, layerOf } from "./layers";
import { SITE_CONTEXT_FLAG } from "./siteContext";

describe("layerOf", () => {
  it("puts the plot context first, whatever its IFC class", () => {
    expect(layerOf({ type: "imported-mesh", metadata: { [SITE_CONTEXT_FLAG]: true, ifcType: "IFCWALL" } })).toBe("site");
  });

  it("sorts catalog items by trade, ids with a suffix included", () => {
    expect(itemLayer("power-outlet-moa09g0o")).toBe("electrical");
    expect(itemLayer("ceiling-lamp")).toBe("electrical");
    expect(itemLayer("toilet")).toBe("sanitary");
    expect(itemLayer("dishwasher-movn72ls")).toBe("sanitary");
    expect(itemLayer("air-conditioning")).toBe("climate");
    expect(itemLayer("sofa")).toBe("furniture");
    expect(itemLayer(undefined)).toBe("furniture");
    // only the catalog's own 8-character suffix: other ids that start alike stay apart
    expect(itemLayer("toilet-paper")).toBe("furniture");
    expect(itemLayer("toiletries")).toBe("furniture");
  });

  it("reads the IFC class of meshes converted from the house model", () => {
    expect(layerOf({ type: "imported-mesh", metadata: { ifcType: "IFCWALLSTANDARDCASE" } })).toBe("walls");
    expect(layerOf({ type: "imported-mesh", metadata: { ifcType: "IfcWindow" } })).toBe("openings");
    expect(layerOf({ type: "imported-mesh", metadata: { ifcType: "IFCCOVERING" } })).toBe("floors");
    expect(layerOf({ type: "slab" })).toBe("floors");
    expect(layerOf({ type: "door" })).toBe("openings");
  });

  it("leaves structure nodes and helpers alone", () => {
    expect(layerOf({ type: "level" })).toBeNull();
    expect(layerOf({ type: "zone" })).toBeNull();
    expect(layerOf({ type: "spawn" })).toBeNull();
  });
});

describe("hiddenNodeIds", () => {
  const nodes = {
    a: { type: "item", asset: { id: "toilet" } },
    b: { type: "item", asset: { id: "sofa" } },
    c: { type: "imported-mesh", metadata: { [SITE_CONTEXT_FLAG]: true } },
    d: { type: "level" },
  };

  it("hides only the nodes of hidden layers", () => {
    expect([...hiddenNodeIds(nodes, new Set(["sanitary", "site"] as const))].sort()).toEqual(["a", "c"]);
    expect(hiddenNodeIds(nodes, new Set()).size).toBe(0);
  });

  it("counts nodes per layer", () => {
    const counts = layerCounts(nodes);
    expect(counts.sanitary).toBe(1);
    expect(counts.furniture).toBe(1);
    expect(counts.site).toBe(1);
    expect(counts.electrical).toBe(0);
  });
});
