---
name: mep-schematics
description: Generate Draw.io XML engineering schematics (Electrical IEC 60617, P&ID, Rack) and reproducible Python load/hydraulic calculation scripts outputting XLSX tables with live formulas.
---

> **Owner's decision `2026-12-23`:** draw.io is out of the chain. Do not generate `.drawio` files: draw the scheme on its PDF sheet from the same data as the tables. The Draw.io steps below are kept as history only.


# MEP Schematics & Engineering Calculations

## Progressive Disclosure References
- Read `docs/CURRENT_CYCLE.md` first to verify active MVP scope and Anti-Goals.
- Read **only** these chapters in `docs/MANIFESTO.md` when needed:
  - **Ch. 7 (Steps 2–3)** — Calculation Layer (Python) and Schematic Layer (Draw.io).
  - **Ch. 10.3** — Draw.io built-in engineering shape libraries.

## Hard Guardrails
1. **No Silent Assumptions:** Pull cable ratings, breaker curves, pump curves, and equipment specs from `00_MASTER_CONTEXT/equipment_datasheets/`. Flag any missing parameter with `[ASSUMPTION]` and ask the user.
2. **Calculation Before Geometry:** Complete Step 2 (Python calculations) and Step 3 (Draw.io logical schematic) and get user sign-off **before** 3D routing in FreeCAD.
3. **Live Formulas Only:** Never hardcode calculated totals in `.xlsx` outputs; use live Excel formulas (`SUM`, multiplication, margin checks) and validate with `scripts/verify_bom.py`.
4. **Red Zone Notice:** Flag electrical short-circuit, selectivity, earthing, and gas/pressure calculations for licensed engineer verification.

## Workflow Steps
1. **Reproducible Python Calculation Script (Ch. 7, Step 2):**
   - Write a deterministic Python script in `02_WORK_IN_PROGRESS/D02_*` or `D03_*` computing:
     - Electrical: active/apparent power (`W`/`kW`), phase balance, breaker sizing, cable cross-section, voltage drop, and reserve margin.
     - HVAC / Plumbing: heat loss (`W`/`kW`), flow rates, hydraulic resistance (`Pa`/`bar`), pipe diameters, and ventilation air exchange (`m³/h`).
   - Export results via `openpyxl` to `.xlsx` with live formulas, clear headers, and unit labels (`mm`, `m²`, `m³`, `W/kW`, `bar/Pa`).
   - Run `uv run python scripts/verify_bom.py --file <output.xlsx>`.
2. **Draw.io XML Schematic Generation (Ch. 7, Step 3 & Ch. 10.3):**
   - Generate valid `.drawio` XML diagrams using standard built-in Draw.io libraries:
     - `Electrical (IEC 60617 / IEEE)` for single-line panel diagrams (MCB, RCD/RCBO, relays, contactors, terminals, sensors).
     - `Rack / Cabinets` for DIN-rail panel and low-voltage cabinet layouts.
     - `Proc. Eng. (P&ID)` for boiler rooms, manifolds, pumps, 3-way valves, heat exchangers, and ventilation.
     - `Floorplans` / `Network` for socket/switch placement and LAN/PoE topologies.
   - Include circuit IDs, cable/pipe tags, ratings, and cross-references matching the `.xlsx` schedule.
2b. **WireViz Harness & Terminal Diagrams (`docs/ECOSYSTEM_INTEGRATION_SPEC.md` Ch. 3):**
   - Author panel terminal blocks, UPS/boiler control wiring, and smart-home cable harnesses as `*.wireviz.yml` inside `02_WORK_IN_PROGRESS/D02_Electrical_Automation/`.
   - Render deterministic vector diagrams (`.svg`) and harness BOM tables (`.bom.tsv`) via `src/karkas_ai/services/wireviz_service.py` (uses system `dot` or falls back automatically to `/data/luna-cad/runtime/freecad/usr/bin/dot`).
   - Attach generated SVGs and BOMs to `03_DELIVERABLES/PKG_01_Electrical/`.
3. **Export Settings (Ch. 10.5):**
   - Export schematics to `PDF` + `SVG` with **Crop** enabled, **Grid** disabled, and vector text preserved.
   - Store working sources in `02_WORK_IN_PROGRESS/D02_Electrical_Automation/` or `D03_MEP_HVAC_Plumbing/`.
