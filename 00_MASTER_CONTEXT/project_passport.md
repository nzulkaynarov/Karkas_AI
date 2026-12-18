# Project Passport

> **Single Source of Truth for Object Context (`00_MASTER_CONTEXT/`)**
> Fill in all fields before starting engineering calculations or CAD modeling.
> Any missing dimension, norm, or equipment spec must be requested from the user or explicitly tagged `[ASSUMPTION]`.

## 1. Object Name & Identification
- **Object Name:** Дом мечты в Янгибазаре (жилой комплекс из 4 зон на участке 30.6 × 30.4 м)
- **Project Code:** KRK-001
- **Project Owner / Architect (ГИП):** Нурбек
- **Site Manager (PM / Прораб):** Камилла
- **Active Cycle:** `MVP v0.1` (see `docs/CURRENT_CYCLE.md`)

## 2. Location & Applicable Norms
- **Location / Region:** Узбекистан, Ташкентская область, посёлок Янгибазар (высокая сейсмичность, резко континентальный климат)
- **Building & Engineering Standards:** ШНК / КМК РУз, ПУЭ РУз, ГОСТ / IEC 60364, ISO 19650 (Red Zone: газоснабжение, контур заземления, несущие конструкции — обязательная подпись лицензированных инженеров)
- **Units Contract:** Length `mm`, Area `m²`, Volume `m³`, Power `W/kW`, Pressure `bar/Pa`

## 3. Inputs & Source Materials
- **Measurements & Plans (`00_MASTER_CONTEXT/inputs_measurements/`):** `План дома - янгибазар.pdf` (1 лист, экспликация и размеры в мм), `План дома - янгибазар.dxf` (36 318 примитивов, 75 текстовых меток), `План дома - янгибазар.ifc` (IFC4, 1911 элементов), `План дома - янгибазар.dae` (474 именованных узла), `План дома - янгибазар.glb`
- **Site Photos (`00_MASTER_CONTEXT/site_photos/`):** `[TBD — ожидаются актуальные фото стройплощадки и щитовой]`
- **Equipment Datasheets (`00_MASTER_CONTEXT/equipment_datasheets/`):** `[TBD — загрузить PDF-паспорта: тепловой насос воздух-вода, СЭС инвертор 3 кВт, газовый котёл 28 кВт, электрокаменка 6–8 кВт, насос/фильтр бассейна]`
- **Base Geometry (`01_BASE_GEOMETRY/`):** `base_shell.FCStd` + `geometry_report.json` + `scene_inventory.json` (габариты 30 640 × 30 410 × 8 341 мм)

## 4. Constraints & Boundaries
- **Structural / Architectural Constraints:** 4 функциональные зоны: (1) Новый 2-эт. дом с перголой и балконом; (2) Реконструируемый Старый 1-эт. дом с расширенной верандой 27.3 м² и котельной 5.5 м² (20.6 м³); (3) Сауна + хозблок 4.2 × 9.0 м и бассейн 3.5 × 7.0 × 1.45 м; (4) Барбекю-павильон 7.3 × 3.4 м, навес 6 м и периметр 30 м.
- **Utility Limits:** `[ASSUMPTION: Выделенная мощность РЭС 15 кВт, 3 фазы 380/220 В, ввод 5×10 мм²; рекомендуется запрос ТУ до 25 кВт]`, СЭС ~3 кВт (7 панелей на южном скате), газовый котёл 28 кВт в котельной старого дома (Red Zone), тепловой насос воздух-вода в новом доме.
- **Red Zone Sign-Off Required:** Structural/seismic calculations, gas systems, and final electrical safety (short-circuit/earthing) require licensed engineer approval.
- **Target Packages in Scope:** `PKG_01_Electrical`, `PKG_03_Fabrication`, `PKG_02_MEP_HVAC`

## 5. Budget Cap & Timeline
- **Total Budget Cap:** `[TBD — уточнить общий бюджетный лимит по этапам в USD/UZS]`
- **Procurement / Contingency Reserve:** 15%
- **Target Milestone Dates:**
  - Intake Complete: `2026-12-18`
  - Pilot Package Release (`v1.0`): `2026-12-18`
  - Site Sign-Off: `[TBD]`
