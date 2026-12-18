---
name: cad-closed-loop
description: FreeCAD and Blender MCP engineering workflow enforcing Closed-Loop Verification (Bounding Box check, 3 orthogonal and 1 isometric screenshots, Restricted Mode, zero Computer Use in CAD).
---

# CAD Closed-Loop Verification Workflow

## Progressive Disclosure References
- Read `docs/CURRENT_CYCLE.md` first to verify active MVP scope and Anti-Goals.
- Read **only** these chapters in `docs/MANIFESTO.md` when needed:
  - **Ch. 2.2** — Closed-Loop Verification & ban on Computer Use.
  - **Ch. 3.1** — B-rep engineering (FreeCAD / OpenCASCADE) vs polygonal visualization (Blender).
  - **Ch. 10.5** — Export matrix (`PDF`, `DXF` 1:1, `STEP`, `IFC`, `PNG`/`GLB`).

## Hard Guardrails
1. **Zero Computer Use:** Never emulate mouse clicks or keyboard input inside FreeCAD or Blender. All actions go through MCP tools or headless Python scripts.
2. **Restricted Mode & Base Geometry Lock:** Keep `Restricted Mode` enabled in `freecad-mcp`. Never modify `01_BASE_GEOMETRY/*` from downstream domains (`D02`–`D05`); link `base_shell.FCStd` read-only.
3. **Commit Before Structural Edits:** Ensure a clean Git checkpoint exists before major parametric or boolean modifications.
4. **Strict Units:** All CAD coordinates and dimensions strictly in `mm`.

## Mandatory Closed-Loop Steps
1. **Select the Right Tool (Ch. 3.1):**
   - Use **FreeCAD** for all B-rep solid geometry, tolerances, routing, CNC/laser sheet parts, and 2D working drawings (`TechDraw`).
   - Use **Blender** only for lighting, materials, ergonomics, landscape, and client visuals (never for manufacturing drawings or CNC export).
2. **Execute Parametric Change via MCP:**
   - Apply geometry edits inside the target domain under `02_WORK_IN_PROGRESS/D0X_*/`.
3. **Run Numeric Geometry Check:**
   - Query and log the **Bounding Box** (`X`, `Y`, `Z` extents in `mm`), volume, and interference/clash checks against adjacent elements and `01_BASE_GEOMETRY/`.
4. **Capture 4 Mandatory Views:**
   - Generate and visually inspect **3 orthogonal projections** (`Front`, `Top`, `Side`) plus **1 isometric view** (use wireframe/X-ray when verifying internal clashes, slopes, or service clearances).
   - Do not mark any modeling step complete until both numeric Bounding Box and all 4 screenshots confirm zero floating parts or unintended intersections.
5. **Export per Matrix (Ch. 10.5):**
   - Construction drawings: `PDF` (A3/A4, strict scale 1:50 / 1:20 / 1:10) + `DXF`.
   - CNC / laser cutting: `DXF` (AutoCAD 2018, strictly `1:1`, closed cut contours and bend lines on separate layers; strip frames, stamps, dimensions, text) + `STEP`.
   - Cross-BIM exchange: `IFC` (architecture/construction) or `STEP` (mechanical/fabrication); never hand off `STL`/`OBJ` for engineering.
   - Client visuals: `PNG` (1920x1080) + optional `GLB`.

## Verified FreeCAD 26.3 / IfcOpenShell 0.9 / Blender 5.3 Recipes
- **IFC import in FreeCAD:** Use `nativeifc.ifc_import.insert(path, doc.Name, strategy=2, shapemode=0, switchwb=False, silent=True)` when avoiding `importers.importIFC` `USE_BREP_DATA` issues.
- **Deterministic IFCs for Git:** Stabilize `GlobalId` with deterministic UUIDv5 (`ifc_kit.stabilize()`) and set fixed header timestamp (`2000-01-01T00:00:00`). Track dimension provenance via `DH_Status` (`замер | решение | предварительно | sketchup`) and `DH_Source` property sets.
- **1:50 Vector Floor Plans:** Slice IFC geometry directly via `dh_engine` (`ifc_section.py` + `shapely` + `matplotlib`, invoked via `uv run python scripts/run_dh_engine.py --mode sheets`) for crisp hatched walls, continuous dimension chains, and automated label-overlap verification.
- **TechDraw Headless Export:** When using FreeCAD `TechDraw`, run with `QT_QPA_PLATFORM=offscreen` and export via SVG/Qt rather than `TechDrawGui.exportPageAsPdf()`.
- **Blender 5.3 GLB Optimization:** Strip decorative high-poly 3D Warehouse vehicles/props and export Draco-compressed `.glb` (`export_draco_mesh_compression_enable=True`) for fast web `<model-viewer>` loading. Never call Collada (`wm.collada_import`) in Blender 5.3+.
