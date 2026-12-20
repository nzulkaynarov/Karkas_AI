import { describe, expect, it } from "vitest";

import type { SceneGraphLike } from "./ehScene";
import { addSiteContext, SITE_CONTEXT_FLAG, type SiteMesh, stripSiteContext } from "./siteContext";

function house(): SceneGraphLike {
  return {
    rootNodeIds: ["site"],
    nodes: {
      site: {
        id: "site",
        type: "site",
        children: ["eh"],
        polygon: { type: "polygon", points: [[0, 0], [10, 0], [10, -10], [0, -10]] },
      },
      eh: { id: "eh", type: "building", name: "EH", parentId: "site", children: ["e1"] },
      e1: { id: "e1", type: "level", name: "EH_E1", parentId: "eh", children: [], metadata: { elevation: 0.5 } },
    },
  };
}

const mesh = (expressId: number, building: string | null, x: number, z: number): SiteMesh => ({
  expressId,
  name: `M${expressId}`,
  ifcType: "IFCWALL",
  building,
  primitives: [{ positions: [x, 0, z, x + 1, 0, z, x, 2, z], normals: [], indices: [0, 1, 2], color: "#ffffff", opacity: 1 }],
});

describe("site context", () => {
  it("puts the other buildings and the yard around the house, not the furnished one", () => {
    const s = house();
    const report = addSiteContext(s, [mesh(1, "NH", 6, -25), mesh(2, "EH", 1, -1), mesh(3, null, -3, 2)], ["EH"]);

    expect(report).toEqual({ meshes: 2, buildings: ["NH"] });
    expect(s.nodes.imesh_site_1).toMatchObject({ type: "imported-mesh", parentId: "site", metadata: { [SITE_CONTEXT_FLAG]: true } });
    expect(s.nodes.imesh_site_2).toBeUndefined();
    expect(s.nodes.site.children).toEqual(["eh", "imesh_site_1", "imesh_site_3"]);
    // outline grows to hold the context with the converter's 5 m margin
    expect((s.nodes.site.polygon as { points: number[][] }).points).toEqual([
      [-8, -30],
      [12, -30],
      [12, 7],
      [-8, 7],
    ]);
    // the house stands at its storey elevation
    expect(s.nodes.e1.baseElevation).toBe(0.5);
  });

  it("is left out of what a variant saves", () => {
    const s = house();
    addSiteContext(s, [mesh(1, "NH", 6, -25)], ["EH"]);
    const own = stripSiteContext(s);
    expect(Object.keys(own.nodes).sort()).toEqual(["e1", "eh", "site"]);
    expect(own.nodes.site.children).toEqual(["eh"]);
    expect(s.nodes.imesh_site_1).toBeDefined(); // the shown scene is untouched
  });
});
