---
name: cross-discipline-audit
description: Mandatory impact analysis across domains D01-D05, RFC generation prior to modifying shared interfaces or base geometry, and Red Zone safety checks.
---

# Cross-Discipline Impact Audit & RFC Protocol

## Progressive Disclosure References
- Read `docs/CURRENT_CYCLE.md` first to verify active MVP scope and Anti-Goals.
- Read **only** these chapters in `docs/MANIFESTO.md` when needed:
  - **Ch. 8** — Red Zone boundaries and technical guardrails.
  - **Ch. 12.1** — Domain-Driven Ownership (`D01`–`D05`) and Two-Tier Decision Rule (Autonomy vs RFC).

## Domain Map (`02_WORK_IN_PROGRESS/`)
- `D01_Architecture_Layout` — Base shell (`01_BASE_GEOMETRY`), walls, openings, floor levels, structural grid.
- `D02_Electrical_Automation` — Panels, circuits, sockets, lighting, low-voltage/automation, cable trays.
- `D03_MEP_HVAC_Plumbing` — Boiler room, heating, ventilation ducts, water supply, drainage slopes, septic.
- `D04_Custom_Fabrication` — Kitchens, built-in cabinetry, metalwork, stairs, CNC/sheet fabrication.
- `D05_Visuals_Landscape` — Interior finishes, lighting visuals, site grading, exterior drainage/landscape.

## Decision Classification (Ch. 12.1)
1. **Local Domain Change (Autonomous within domain):**
   - Stays strictly inside one domain without shifting shared coordinates, power/water loads, penetrations, or `01_BASE_GEOMETRY`.
   - Execute in `02_WORK_IN_PROGRESS/D0X_*` and log the decision.
2. **Cross-Discipline or Base Geometry Change (RFC Mandatory):**
   - Any move of outlets, plumbing points, exhaust ducts, wall partitions, openings, cabinetry tied to utilities, or structural penetrations.
   - **Stop before editing.** Produce a structured RFC and wait for explicit user approval.

## Audit & RFC Checklist
1. **Impact Matrix (`D01`–`D05`):**
   - Explicitly evaluate every domain (`D01` through `D05`) and state either `No impact` or the exact geometric/load/BOM consequence (with dimensions in `mm`, power in `W/kW`, pressure in `bar/Pa`).
2. **Red Zone Screening (Ch. 8.1):**
   - Check if the change touches any Red Zone area:
     - Load-bearing structures, foundations, slabs, roof trusses, seismic resistance.
     - Gas supply, gas boiler flues, or pressure vessels.
     - Final electrical safety (short-circuit currents, selectivity, RCD/RCBO wiring, earthing resistance).
   - If triggered, mark `[RED ZONE — LICENSED ENGINEER SIGN-OFF REQUIRED]` and refuse to certify.
3. **Draft RFC Summary:**
   - Include: `RFC ID`, `Origin Domain`, `Proposed Change`, `Affected Domains (D01–D05)`, `Updated Inputs/Datasheets`, `Red Zone Status`, `Deliverables to Re-issue & Archive`, and `Approval Prompt`.
4. **Post-Approval Sequence & Karkas Desk v0.2 Automation (Ch. 7, Step 6):**
   - Record cross-discipline requests in `02_WORK_IN_PROGRESS/rfc_register.json` (via `POST /api/rfcs`, field voice webhook, or `AiAssistantService` Diff cards in `Karkas Desk v0.2`).
   - Run closed-loop rebuild via `refresh_eh_derived_artifacts()` so changes propagate across `dream_home.ifc`, `PKG_01`–`PKG_04`, `STEP/DXF 1:1`, and `04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx` (archiving superseded versions to `99_ARCHIVE/`).
   - Wait for human approval before transitioning any package from `ЧЕРНОВИК` to `УТВЕРЖДЕНО` or certifying `Red Zone` nodes.
