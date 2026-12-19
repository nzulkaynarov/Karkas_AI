---
name: deliverable-packager
description: Assemble standardized contractor packages under 03_DELIVERABLES/PKG_XX/ with 4 mandatory files, QR-code version stamps, DRAFT watermarks, BOM validation, and 99_ARCHIVE versioning.
---

# Deliverable Packager (Poka-Yoke Release Pipeline)

## Progressive Disclosure References
- Read `docs/CURRENT_CYCLE.md` first to confirm active MVP package scope and Poka-Yoke requirements.
- Read **only** these chapters in `docs/MANIFESTO.md` when needed:
  - **Ch. 7 (Step 5)** — Mandatory 4-file contractor package structure.
  - **Ch. 10.4–10.5** — PDF/DXF/XLSX assembly tools and export requirements.
  - **Ch. 14.2** — Poka-Yoke controls (traffic-light status, `ЧЕРНОВИК` watermark, QR version check).

## Permission Gate
- **Autonomous Drafts (Owner Pre-Approval `2026-12-19`):** Draft (`ЧЕРНОВИК`) builds into `03_DELIVERABLES/` and archiving superseded drafts into `99_ARCHIVE/` are pre-approved autonomously.
- **Human Sign-Off Required:** Switching any deliverable to **`УТВЕРЖДЕНО`** (`--approved`, Green status) strictly requires explicit human Poka-Yoke confirmation. Never overwrite an approved deliverable without archiving the prior version first.

## Mandatory 4-File Package Structure (`03_DELIVERABLES/PKG_XX/`)
Every contractor package must contain these 4 standardized files:
1. `01_TZ_and_RFQ.pdf` — Technical specification (ТЗ), scope of work, acceptance criteria, and standardized RFQ form for apples-to-apples contractor quotes.
2. `02_Drawings.pdf` — Working 2D drawings (`TechDraw` / `ezdxf`) with dimensions, elevations, sections, **version QR-code**, and **`ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА`** watermark if unapproved.
3. `03_Schematics_Bindings.pdf` — Single-line / P&ID schematics, cable/pipe schedules, and cross-discipline interface bindings.
4. `04_BOM_Spec.xlsx` — Complete bill of materials with exact SKUs, live `SUM` formulas, quantities, and calculated route lengths.

## Assembly & Verification Steps
1. **Validate BOM First:**
   - Run `uv run python scripts/verify_bom.py --file <path_to_04_BOM_Spec.xlsx>`.
   - Fix any `#REF!`, `#VALUE!`, missing `SUM` formulas, or negative quantities before packaging.
2. **Prepare Draft vs Approved Status (Ch. 14.2):**
   - Default to **Draft** (Yellow status) with `ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА` watermark until explicit user confirmation (Sign-Off).
   - Switch to **Approved** (`--approved`, Green status) only after explicit human sign-off.
3. **Stamp PDFs & Archive Previous Version:**
   - Run:
     ```bash
     uv run python scripts/build_deliverable.py --pkg <PKG_NAME> --version <v1.0>
     ```
   - Verify the script archives any prior version in `03_DELIVERABLES/<PKG_NAME>/` into `99_ARCHIVE/<PKG_NAME>/` and records a short `Changelog`.
4. **Refresh Master Budget & Final Quality Check:**
   - Whenever any package BOM changes, run `uv run python scripts/build_master_budget.py` and verify `04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx` with `verify_bom.py`.
   - Confirm all 4 files exist, PDF pages include readable version + QR-code without stamp overlap (`≥ 25 mm` bottom reserve), XLSX fits to 1 page wide when exported to PDF, and `uv run pytest tests/test_repo_integrity.py -q` passes.
