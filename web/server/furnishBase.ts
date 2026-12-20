/**
 * Builds the furnish page's scene on the server (Node), from the current models:
 * dream_home.ifc converted by Pascal's own IFC converter and adapted to the house as the model
 * holds it (wall thickness, openings and arches, slabs and ceilings), plus the whole plot from
 * yangibazar.ifc. The browser only loads the result and lays the variant's items on it.
 *
 * Run by the portal (services/furnish_base.py), bundled by vite.server.config.ts:
 *   node web/dist-server/furnish-base.mjs <request.json>
 * request.json: { house_ifc, site_ifc, section_json, openings_json, wasm_dir, out_json, sources }.
 */
import { readFileSync, renameSync, writeFileSync } from "node:fs";

import { convertIfcToPascal } from "@pascal-app/ifc-converter";

import type { EhOpeningItem, EhSectionResponse } from "../src/types/api";
import { adaptEhScene, addPassages, addSpawn, applyPlates, keepLevels, type SceneGraphLike } from "../src/furnish/ehScene";
import { readPlates } from "../src/furnish/ifcPlates";
import { addSiteContext, readSiteMeshes } from "../src/furnish/siteContext";

/** The building the page furnishes; the plot's own copy of it is left out of the context. */
const FURNISHED_BUILDING = "EH";
const FURNISHED_LEVELS = ["EH_E1"];
const SPAWN_ROOM = "Гостиная-столовая";

interface Request {
  house_ifc: string;
  site_ifc: string;
  section_json: string;
  openings_json: string;
  wasm_dir: string;
  out_json: string;
  sources: Record<string, string>;
}

async function main(): Promise<void> {
  const request = JSON.parse(readFileSync(process.argv[2], "utf-8")) as Request;
  const wasm = request.wasm_dir.endsWith("/") ? request.wasm_dir : `${request.wasm_dir}/`;
  const started = Date.now();
  const house = new Uint8Array(readFileSync(request.house_ifc));
  const section = JSON.parse(readFileSync(request.section_json, "utf-8")) as EhSectionResponse;
  const openings = JSON.parse(readFileSync(request.openings_json, "utf-8")) as EhOpeningItem[];

  const scene = (await convertIfcToPascal(house, () => {}, { wasmPath: wasm })) as unknown as SceneGraphLike;
  const plates = await readPlates(house.slice(), wasm);
  keepLevels(scene, FURNISHED_LEVELS);
  applyPlates(scene, plates);
  const plan = { openings: section.openings, passages: section.passages ?? [], opening_records: openings };
  const adapt = adaptEhScene(scene, plan);
  const passages = addPassages(scene, plan);
  addSpawn(scene, SPAWN_ROOM);
  const site = await readSiteMeshes(new Uint8Array(readFileSync(request.site_ifc)), wasm);
  const context = addSiteContext(scene, site, [FURNISHED_BUILDING]);

  const result = {
    kind: "furnish_base",
    built_at: new Date().toISOString(),
    sources: request.sources,
    report: {
      seconds: Math.round((Date.now() - started) / 100) / 10,
      nodes: Object.keys(scene.nodes).length,
      walls_thickness_fixed: adapt.wallsThickness,
      openings_placed: adapt.openingsPlaced,
      openings_unmatched: adapt.openingsUnmatched,
      meshes_to_walls: adapt.meshesToWalls,
      passages,
      site: context,
    },
    scene,
  };
  const tmp = `${request.out_json}.tmp`;
  writeFileSync(tmp, JSON.stringify(result));
  renameSync(tmp, request.out_json);
  console.log(`FURNISH_BASE_RESULT ${JSON.stringify(result.report)}`);
}

main().catch((exc: unknown) => {
  console.error(exc instanceof Error ? (exc.stack ?? exc.message) : String(exc));
  process.exit(1);
});
