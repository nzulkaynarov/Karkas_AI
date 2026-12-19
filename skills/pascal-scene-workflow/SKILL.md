---
name: pascal-scene-workflow
description: Pascal Editor/CLI/MCP workflow for 2D/3D building layouts, Scan-to-BIM (iPhone LiDAR / RoomPlan), read-only viewer embedding, Boundary Contract enforcement, and anti-footgun guardrails.
---

# Pascal Scene & Scan-to-BIM Workflow

## Progressive Disclosure References
- Read `docs/CURRENT_CYCLE.md` first to verify active cycle scope and Anti-Goals.
- Read `docs/ECOSYSTEM_INTEGRATION_SPEC.md` (Ch. 1–2) for the Boundary Contract and verified `@pascal-app` packages.
- Read **only** these chapters in `docs/MANIFESTO.md` when needed:
  - **Ch. 3.1** — B-rep engineering (FreeCAD) vs layout/visualization tools.
  - **Ch. 10.5** — Export matrix (`PDF`, `DXF` 1:1, `STEP`, `IFC`, `GLB`).
  - **Ch. 12** — Domain UX, client approvals, and mobile site viewing.

## Hard Boundary Contract
1. **Allowed in Pascal:** Building shells, levels, 2D/3D floor-plan review, iPhone LiDAR `RoomPlan` Scan-to-BIM intake, wall cutaways, client Selections, and mobile/tablet site walkthroughs (`@pascal-app/viewer` in `read-only lease` mode).
2. **Forbidden in Pascal:** Never export CNC/laser cutting contours, sheet-metal bending patterns, custom cabinetry cut-lists, or structural/boiler fabrication drawings from Pascal. All precision manufacturing (`STEP`, `DXF` 1:1, `TechDraw`) strictly belongs to **FreeCAD** (`freecad-mcp`).
3. **WireViz & Draw.io Separation:** Electrical single-line schematics stay in Draw.io; terminal harnesses and smart-home pinouts stay in WireViz (`*.wireviz.yml`).

## 4 Anti-Footgun Rules (Mandatory)
1. **One Agent per Local Process:** The local `pascal` HTTP runtime shares one active scene in SQLite (`~/.pascal/data/pascal.db`). Never connect two parallel agents to the same process; isolate concurrent runs via separate `PASCAL_HOME` / `PASCAL_DATA_DIR`.
2. **No Duplicate MCP Registration:** If using the `pascal-agent-skills@pascal` plugin in Claude Code, remove any manual registration (`claude mcp remove --scope user pascal`).
3. **Viewer Singleton:** Mount strictly **one** active `@pascal-app/viewer` 3D scene per web page, call `useScene.getState().setReadOnly(true)` for field/client views, and call `useScene.getState().unloadScene()` on unmount.
4. **Local Assets (Self-Host / Air-Gap):** Default viewer assets resolve against `https://editor.pascal.app`. Always pass absolute same-origin URLs (`${window.location.origin}/api/...`) to `<GlbScene url={...} />` and call `configureViewer({ assetsBaseUrl: ... })` to avoid external CDN leaks in closed networks.

## Standard Workflow Steps
1. **Check Runtime Health:**
   ```bash
   PASCAL_HOME=/tmp/pascal_check npx --yes --package=@pascal-app/cli pascal doctor
   npx --yes --package=@pascal-app/cli pascal mcp status
   ```
2. **Scan-to-BIM (iPhone LiDAR / RoomPlan):**
   - Upload `CapturedRoom.json` / `.usdz` / `.zip` via Karkas Desk Step 2 (`/api/lidar/upload`).
   - Review the `SketchUp → LiDAR (Δ мм)` table and verify every opening change carries the `±20 мм` Poka-Yoke notice (tape-measure verification is required before releasing `PKG_03_Fabrication` orders).
3. **Closed-Loop Sync:**
   - Accepted room/opening changes persist into `eh_table.csv` (`статус="замер"`, `источник="iPhone LiDAR RoomPlan (...)"`), pass all `dh_engine` invariant checks, and rebuild `dream_home.ifc`, `preview_eh.glb`, all 4 contractor packages (`PKG_04`, `PKG_01`, `PKG_02`, `PKG_03` including `STEP`/`DXF 1:1`), and `04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx`.
