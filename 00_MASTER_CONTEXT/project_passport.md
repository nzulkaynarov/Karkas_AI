# Project Passport

> **Single Source of Truth for Object Context (`00_MASTER_CONTEXT/`)**
> Fill in all fields before starting engineering calculations or CAD modeling.
> Any missing dimension, norm, or equipment spec must be requested from the user or explicitly tagged `[ASSUMPTION]`.

## 1. Object Name & Identification
- **Object Name:** Дом мечты в Янгибазаре (Очередь 1: Старый дом EH; Очередь 2: Новый дом NH, Сауна SB, Бассейн)
- **Project Code:** KRK-001
- **Object Class:** private_house
- **Floor Area (m²):** 280,2 — расчёт по моделям, все здания участка: Старый дом EH 104,49 (сумма помещений `dream_home.ifc`, без веранды 27,3), Новый дом NH ≈ 137,95 (перекрытия 1-го и 2-го этажей `yangibazar.ifc`, 71,25 + 66,70, концепция), Сауна SB ≈ 37,8 (перекрытие `yangibazar.ifc`)
- **Floors:** 2 — Новый дом NH (Очередь 2); Старый дом EH и Сауна SB — 1 этаж (по моделям)
- **Building Height (m):** 8,34 — Новый дом NH, от земли до верха кровли по `yangibazar.ifc`; Старый дом EH — 6,75 (до конька, `dream_home.ifc`), Сауна SB — 4,23
- **Project Owner / Architect (ГИП):** Нурбек
- **Site Manager (PM / Прораб):** Камилла
- **Active Cycle:** `Цикл 2 — v0.2` (see `docs/CURRENT_CYCLE.md`)
- **Standing Owner Directive (2026-12-19):** Автономный выпуск черновиков пакетов (`03_DELIVERABLES/`), архивация (`99_ARCHIVE/`) и `git push` предварительно одобрены владельцем без промежуточных запросов (финальный статус `УТВЕРЖДЕНО` и приёмка `Red Zone` остаются за человеком).

## 2. Location & Applicable Norms
- **Location / Region:** Узбекистан, Ташкентская область, посёлок Янгибазар (высокая сейсмичность, резко континентальный климат)
- **Building & Engineering Standards:** ШНК / КМК РУз, ПУЭ РУз, ГОСТ / IEC 60364, ISO 19650 (Red Zone: газоснабжение, контур заземления, несущие конструкции — обязательная подпись лицензированных инженеров)
- **Units Contract:** Length `mm`, Area `m²`, Volume `m³`, Power `W/kW`, Pressure `bar/Pa`

## 3. Inputs & Source Materials
- **Measurements & Plans (`00_MASTER_CONTEXT/inputs_measurements/`):** `План дома - янгибазар.pdf`, `План дома - янгибазар.dxf`, `План дома - янгибазар.ifc`, `План дома - янгибазар.dae`, `План дома - янгибазар.glb`, папка фактов `facts/` (`brief.md`, `eh_model.md`, `eh_table_seed.md`, `reference_inventory.md`, `reference_conversion.md`)
- **Site Photos (`00_MASTER_CONTEXT/site_photos/`):** `[TBD — ожидаются актуальные фото стройплощадки и обмеры EH по PKG_04]`
- **Equipment Datasheets (`00_MASTER_CONTEXT/equipment_datasheets/`):** `KRK001_Ref_Boiler28kW_BKN150L_DRAFT.pdf` (`[ASSUMPTION / РЕФЕРЕНС]`, проиндексирован в `ollama/bge-m3` RRF). `[TBD — заменить/дополнить официальными PDF-паспортами: газовый котёл 28 кВт, БКН 150 л, ТН воздух-вода, СЭС инвертор 3 кВт, электрокаменка 7.5 кВт, фильтр/насос бассейна]`
- **Base Geometry (`01_BASE_GEOMETRY/`):** `yangibazar.ifc` (1.83 МБ, 763 эл. усадьбы), `dream_home.ifc` (466 КБ, параметрический B-rep `EH` со статусами `DH_Status`), `base_shell.FCStd` (142 КБ), `preview.glb` (762 КБ), `preview_eh.glb`

## 4. Constraints & Boundaries
- **Structural / Architectural Constraints:**
  - **Очередь 1 (строится сейчас — Старый дом `EH`, 13 000 × 10 300 мм):** наружные и внутренние несущие стены `С1`–`С6` из стандартного кирпича в 1,5 кирпича (`380 мм`) + ц/п штукатурка с двух сторон (`2×20 мм` = `420 мм`); перегородки `П1`, `П2` — пол-кирпича со штукатуркой (`160 мм`); перегородки санузла при спальне `П3`–`П5` — ГКЛ на металлокаркасе с утеплителем (`120 мм`); фундамент из блоков ЖБИ (`~+500 мм` над землёй); пол по грунту (засыпка, клинец, черновая стяжка с сеткой, водяной тёплый пол, чистовая стяжка); перекрытие — плиты ЖБИ с подшивкой ГКЛ, чистая высота потолка `2700 мм`; входные двери `Д1` (`1400×2100`) и `Д2` (`900×2100`) из термо-стеклопакетов. Веранда `27.3 м²` (пристройка к стене `+Y`) и Котельная `4.47 м²` (`пом. 6`).
  - **Помещения Старого дома `EH` (`пом. 1`–`пом. 8`):** `пом. 1` Детская (`17.89 м²`), `пом. 2` Ванная (`5.17 м²`), `пом. 3` Мастер-спальня (`14.28 м²`), `пом. 4` Холл (`2.50 м²`), `пом. 5` Гостиная-столовая (`41.85 м²`), `пом. 6` Котельная 28 кВт (`4.47 м²`), `пом. 7` Душевая/стирка (`5.01 м²`), `пом. 8` Кухня (`13.32 м²`). Площади в чистоте — по стенам модели `dream_home.ifc` (`IfcSpace`, обмер LiDAR `2026-12-19`), уточнены `2026-12-20` (ранее из SketchUp: 17.8 / 5.1 / 15.0 / 2.5 / 42.0 / 5.5 / 4.8 / 15.1).
  - **Очередь 2 (концептуальный план, сейчас закладываются только гильзы/резервы):** Новый 2-эт. дом `NH` (`9 500 × 7 500 мм`: Кухня-гостиная 39.9 м², Техническая 4.3 м², 2 эт. спальни + СЭС 3 кВт), Сауна/Хозблок `SB` (`4 200 × 9 000 мм`), Бассейн `3 500 × 7 000 мм`, Барбекю-павильон `7 300 × 3 400 мм`.
  - **Критичный риск `[ASSUMPTION / SKETCHUP]`:** все 9 окон `О1`–`О9` Старого дома в SketchUp нарисованы «на глаз» — подлежат обязательному натурному обмеру по пакету `PKG_04_General_Works`.
- **Utility Limits:** ввод — одна фаза 230 В (со слов владельца 22.12.2026); счётчик снаружи у форточки котельной, основной щит участка в котельной. Выделенная мощность не названа: вводной автомат и кабель выбираются по ней. `[ASSUMPTION: кабели ввода 5×16 и 5×10 с двумя жилами в запас под три фазы; расчётная одновременная нагрузка старого дома — в пакете PKG_01]`, газовый котёл `28 кВт` в котельной `пом. 6` (Red Zone), СЭС `~3 кВт` и ТН воздух-вода в планах Очереди 2.
- **Red Zone Sign-Off Required:** Structural/seismic calculations, gas systems, and final electrical safety (short-circuit/earthing) require licensed engineer approval.
- **Target Packages in Scope:** `PKG_04_General_Works`, `PKG_01_Electrical`, `PKG_03_Fabrication`, `PKG_02_MEP_HVAC`

## 5. Budget Cap & Timeline
- **Total Budget Cap:** $42,456.96 — расчёт по сводной смете `04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx` (20.12.2026): прямые затраты Оч.1 EH `$33,736.10` + Оч.2 `$3,183.00` = `$36,919.10`, резерв 15 % `$5,537.86`; класс точности 3 (−15…+20 %, по ведомостям допущенных пакетов, 22.12.2026); только материалы и изделия — без работ, доставки и НДС; проёмы OP-* учтены в PKG_03, не в PKG_04
- **Procurement / Contingency Reserve:** 15%
- **Target Milestone Dates:**
  - Intake Complete: `2026-12-18`
  - Pilot Package Release (`v1.0`/`v1.1` Drafts): `2026-12-19` (`4/4`: `PKG_01 v1.1`, `PKG_02 v1.0`, `PKG_03 v1.0`, `PKG_04 v1.1` + `D05 1080p`)
  - Site Sign-Off: `[TBD — после натурного обмера EH и приёмки Red Zone]`
