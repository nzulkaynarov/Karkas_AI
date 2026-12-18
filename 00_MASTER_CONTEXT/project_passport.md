# Project Passport

> **Single Source of Truth for Object Context (`00_MASTER_CONTEXT/`)**
> Fill in all fields before starting engineering calculations or CAD modeling.
> Any missing dimension, norm, or equipment spec must be requested from the user or explicitly tagged `[ASSUMPTION]`.

## 1. Object Name & Identification
- **Object Name:** `[TBD — e.g., Karkas House Pilot #01]`
- **Project Code:** `[TBD — e.g., KRK-001]`
- **Project Owner / Architect (ГИП):** `[TBD]`
- **Site Manager (PM / Прораб):** `[TBD]`
- **Active Cycle:** `MVP v0.1` (see `docs/CURRENT_CYCLE.md`)

## 2. Location & Applicable Norms
- **Location / Region:** `[TBD — Country, City, Climate Zone, Seismic Zone]`
- **Building & Engineering Standards:** `[TBD — e.g., SP / SNiP / PUE / IEC 60364 / Eurocode]`
- **Units Contract:** Length `mm`, Area `m²`, Volume `m³`, Power `W/kW`, Pressure `bar/Pa`

## 3. Inputs & Source Materials
- **Measurements & Plans (`00_MASTER_CONTEXT/inputs_measurements/`):** `[List files, dates, and measurement tolerances]`
- **Site Photos (`00_MASTER_CONTEXT/site_photos/`):** `[List photo sets and dates]`
- **Equipment Datasheets (`00_MASTER_CONTEXT/equipment_datasheets/`):** `[List manufacturer PDFs and model numbers]`
- **Base Geometry (`01_BASE_GEOMETRY/`):** `[Link to approved base_shell.FCStd / version]`

## 4. Constraints & Boundaries
- **Structural / Architectural Constraints:** `[TBD — load-bearing walls, ceiling heights, existing openings]`
- **Utility Limits:** `[TBD — allocated electrical power in kW / phases, water pressure in bar, drainage slope]`
- **Red Zone Sign-Off Required:** Structural/seismic calculations, gas systems, and final electrical safety (short-circuit/earthing) require licensed engineer approval.
- **Target Packages in Scope:** `[TBD — e.g., PKG_01_Electrical, PKG_03_Fabrication]`

## 5. Budget Cap & Timeline
- **Total Budget Cap:** `[TBD — currency & ceiling]`
- **Procurement / Contingency Reserve:** `[TBD — e.g., 10–15%]`
- **Target Milestone Dates:**
  - Intake Complete: `[YYYY-MM-DD]`
  - Pilot Package Release (`v1.0`): `[YYYY-MM-DD]`
  - Site Sign-Off: `[YYYY-MM-DD]`
