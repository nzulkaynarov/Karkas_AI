# PROJECT_MEMORY.md — Оперативная память и реестр архитектуры `Karkas AI`

> **Назначение:** единая долговременная память проекта для всех ИИ-агентов (Antigravity / Gemini, Claude Code, Cursor, Codex, локальные модели Ollama).
> **Актуальность:** `2026-12-20` · **Активный цикл:** `Цикл 2 — v0.2` (Трек А завершён; Трек Б: LiDAR-обмер `EH` принят владельцем `2026-12-20`).

---

## 1. Постоянные правила владельца (активны с `2026-12-19`)

- **Автономная работа без запросов одобрения:** владелец (ГИП Нурбек) выдал постоянное предварительное одобрение (`Owner Pre-Approval`) на выпуск черновиков пакетов в `03_DELIVERABLES/`, архивирование прошлых ревизий в `99_ARCHIVE/` и `git push origin main`. Не останавливаться для промежуточных подтверждений и не спрашивать одобрения в финальных ответах.
- **Жёсткие инженерные предохранители (не отменяются):**
  - `Base Geometry Lock`: `01_BASE_GEOMETRY/*` доступно доменам `D02`–`D05` строго в режиме `read-only`.
  - Poka-Yoke: все неутверждённые PDF выходят с водяным знаком `ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА` и живым QR-кодом; перевод в `УТВЕРЖДЕНО` (`--approved`) возможен только после явного человеческого Sign-Off.
  - Нет тихих допущений: неподтверждённые размеры (`sketchup`, `предварительно`) и ориентировочные цены маркируются `[ASSUMPTION]`.
  - `Red Zone`: газовый котёл `28 кВт`, дымоход/вентиляция `Ø150 мм`, САКЗ `DN20`, дверь котельной `Д3` (`≥250 см²`), опрессовка ТП `6 бар`, заземление `R ≤ 4 Ом`, УЗО `10 мА` и расчёт конструктива требуют подписи лицензированного инженера.
- **Языковой контракт:** ответы пользователю, UI, PDF-чертежи и BOM — на русском (`ru`); код, идентификаторы, докстринги, комментарии, логи и Git-коммиты — на английском (`en`).

---

## 2. Хронологический журнал вех (Git History)

| Коммит | Этап / Что сделано |
| :--- | :--- |
| `6c4e3f9` | Bootstrap структуры ISO 19650, `AGENTS.md`, `CLAUDE.md`, `.mcp.json`, 4 базовых `SKILL.md`, `build_deliverable.py`, `verify_bom.py`, `test_repo_integrity.py`. |
| `c9e540b` | `Karkas Desk MVP v0.1`: FastAPI + React/Vite SPA на `:8090`, headless мост `FreeCAD` / `Blender`, импорт базовой геометрии, мобильный QR-экран `/status/{pkg}/{version}`. |
| `0c2e955` | Первичный выпуск `PKG_01_Electrical v1.0` (расчёт нагрузок, SLD Draw.io, BOM). |
| `0b17888` | Интеграция `Dream_home.zip`: лёгкие `yangibazar.ifc` (`1.83 MB`), `dream_home.ifc` (`466 KB`), `preview.glb` (`762 KB`), `preview_eh.glb` (`61 KB`); изолированный `dh_engine` (`Python 3.13.18`, `233/233 CHECK OK`); расшифрованы `пом. 1`–`пом. 8` `EH`; `PKG_04_General_Works v1.0` (176 замеров); поэтапный `PKG_01_Electrical v1.1` в истинных координатах IFC (`eh_section_1200.json`). |
| `bf85a15` | Внедрение `docs/ECOSYSTEM_INTEGRATION_SPEC.md` (`Pascal CLI/MCP` + `@pascal-app/viewer` singleton `read-only lease`, `WireViz` через встроенный Graphviz `14.1.2`, сверка ревизий `pdf2takeoff`); `JobQueueManager(concurrency=1)`; Split-Screen `WorkspacePage` (4 шага); `roomplan_service.py` (iPhone LiDAR `±20 мм`); `AiAssistantService`; opt-in `docker/docker-compose.ecosystem.yml`. |
| `be0e1ae` | Выпуск `PKG_02_MEP_HVAC v1.0` (котёл `28 кВт`, БКН `150 л`, 9 петель ТП `576 м`, 14 точек ВК/К1, P&ID); исправлен отступ под QR на листе 1 `PKG_04_General_Works v1.1` (`QR_RESERVE_MM = 25.0`); в ИИ-ГИП добавлена карточка `update_mep`. |
| `3d07e21` | Выпуск `PKG_03_Fabrication v1.0` (16 живых проёмов из `eh_table.csv`, кухня `КХ-1` `3600×600×2220 мм` и кожух `КМ-1`: FreeCAD `STEP` + чистые ЧПУ `DXF 1:1` + 4 вида `Closed-Loop`); сводная смета `04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx` (`$43,049.96` с резервом 15%, без двойного счёта `OP-*`); переключение локальной LLM на быструю `ollama_chat/qwen2.5-coder:7b`; в ИИ-ГИП добавлена карточка `update_fabrication`. |
| `96c6f2a` | `D05_Visuals_Landscape` (`3 × 1920×1080` Blender EEVEE рендера + галерея `/api/visuals`); `datasheet_rag_service.py` (`Docling Serve` + `LiteLLM ollama/bge-m3` 1024-dim + RRF `k=60`) + референсный PDF `KRK001_Ref_Boiler28kW_BKN150L_DRAFT.pdf`; постоянный сервис `systemd --user karkas-desk.service`; Playwright E2E (`4/4 passed`, кэшированный `chromium-1140`). |
| `LiDAR 2026-12-20` | Принят владельцем обмер iPhone LiDAR RoomPlan от `2026-12-19` (5 помещений, `scripts/apply_lidar_survey_20261219.py`): `eh_table.csv` — `130` значений `замер`, `37` `предварительно`; спаренные окна `О10`–`О12` вместо блоков `2400 мм`, окна `О6` на объекте нет; опуск потолка ГКЛ `330 мм`. Пересобраны `dream_home.ifc` (`216` проверок `dh_engine`), `preview_eh.glb`, все 4 пакета и смета. Версия в тексте PDF берётся из `package_meta.json` (`read_draft_version`). Исходный `Lidar_scan.zip` — в `/data/backups/karkas_ai/Lidar_scan_20261219.zip`. |
| `Этап 1 2026-12-20` | Доступ по токенам и ролям (`ГИП` / `прораб` / `гость`, default-deny, cookie-сессия, Sign-Off фиксирует вошедшего ГИПа), публичная только QR-страница; `Base Geometry Lock` в коде (`428` без `confirm_base_geometry`, диалог в UI); транзакционная пересборка с откатом (`services/rebuild_tx.py`); одна архивная папка на выпуск и приоритет свежего PDF над старым штампованным; марки проёмов в `PKG_03` из живых данных (`PKG_03 v1.2`); CI GitHub Actions; `.env` → `600`. |

---

## 3. Проверенные рантаймы и сервисы хоста (не дублировать!)

- **Веб-портал `Karkas Desk`:** постоянный сервис `systemd --user karkas-desk.service` (`Linger=yes`, bind `0.0.0.0:8090`).
  - Tailscale (основной URL для QR-штампов): `http://100.65.202.127:8090`
  - LAN: `http://192.168.88.241:8090`
- **FreeCAD B-rep / STEP / Mesh (`FreeCAD 26.3.0`):** `/data/luna-cad/runtime/freecad/usr/bin/freecadcmd <script.py>` (модули `FreeCAD`, `Part`, `Mesh` доступны именно в `freecadcmd`, а не в голом `.../usr/bin/python`).
- **Движок `dh_engine` (`Python 3.13.18` — `ifcopenshell`, `shapely`, `matplotlib`):** `/data/luna-cad/runtime/freecad/usr/bin/python` через адаптер `scripts/run_dh_engine.py`.
- **Graphviz `dot` для `WireViz`:** `/data/luna-cad/runtime/freecad/usr/bin/dot` (подхватывается автоматически в `scripts/start_desk.sh` и `wireviz_service.py`).
- **Blender 5.3 headless:** `/data/luna-cad/runtime/blender/blender -b --factory-startup`.
- **Локальная Ollama (`ollama.service`, `http://127.0.0.1:11434`, SSD `/data/ollama/models`):**
  - Чат ИИ-ГИПа: `ollama_chat/qwen2.5-coder:7b` (через `litellm`, ~`15 с` на CPU; `qwen3:8b` не использовать по умолчанию из-за `<think>` задержек).
  - Эмбеддинги RAG: `ollama/bge-m3` (`1024`-dim, RU/EN, через `litellm.aembedding`).
- **Опциональные внешние сервисы (не дублировать контейнеры):**
  - `LiteLLM Proxy` (`http://127.0.0.1:4000`, требует `LITELLM_API_KEY`).
  - `Langfuse` (`http://127.0.0.1:3001`, требует `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`).
  - `Docling Serve CPU` (`DOCLING_SERVE_URL=http://192.168.192.2:5001`, внешний стек требует `DOCLING_API_KEY`; без ключа автоматически работает локальный парсер PDF/Markdown + живые векторы `ollama/bge-m3`).
  - Архивная копия исходного архива: `/data/backups/karkas_ai/Dream_home.zip` (`471 MB`, вне репозитория).
- **Кэш Playwright:** `/home/umarbek/.cache/ms-playwright/chromium-1140/chrome-linux/chrome` (установка пакета строго с `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`).

---

## 4. Снимок выпущенных пакетов и бюджета (`KRK-001`, все `ЧЕРНОВИК`, пересчитаны по LiDAR `2026-12-19`)

| Пакет / Артефакт | Версия | Готовность | Оч.1 EH, USD | Оч.2 План, USD | Итого, USD | Ключевые особенности / Риски |
| :--- | :---: | :---: | ---: | ---: | ---: | :--- |
| `PKG_01_Electrical` | `v1.2` | `100%` | `$2,413.10` | `$2,271.00` | `$4,684.10` | План 1:50 IFC, `WireViz` жгут ИБП/котла, `Red Zone`: `R≤4 Ом`, УЗО `10 мА`, СЭС. |
| `PKG_02_MEP_HVAC` | `v1.1` | `100%` | `$6,841.20` | `$602.00` | `$7,443.20` | Котёл `28 кВт` + БКН `150 л`, 9 петель ТП (`580 м`), 14 точек ВК/К1, `Red Zone`: газ/САКЗ/`Ø150`/`6 бар`. |
| `PKG_03_Fabrication` | `v1.2` | `100%` | `$11,569.40` | `$310.00` | `$11,879.40` | 18 изделий проёмов (`15/18` по замеру), `КХ-1` (`3600×600×2220`) и `КМ-1` (`STEP` + `DXF 1:1`), `Д3` `Red Zone`. |
| `PKG_04_General_Works` | `v1.3` | `100%` | `$12,912.40` | `$0.00` | `$12,912.40` | Коробка/отделка `ST-*`/`FL-*` (`176` строк обмера); проёмы `OP-*` (`$6,950.00`) исключены из сводной (учтены в `PKG_03`). |
| **Прямые затраты (Подитог)** | — | **`4/4`** | **`$33,736.10`** | **`$3,183.00`** | **`$36,919.10`** | `[ASSUMPTION]` Материалы/оборудование без СМР, доставки и НДС. |
| **Резерв 15%** | — | — | `$5,060.41` | `$477.45` | `$5,537.86` | По `00_MASTER_CONTEXT/project_passport.md`. |
| **`Master_Budget_KRK001.xlsx`** | — | — | **`$38,796.51`** | **`$3,660.45`** | **`$42,456.96`** | Живые формулы `=SUM`/`=SUMIF`, проверено `verify_bom.py`. |

---

## 5. Следующие шаги (Трек Б — Полевая проверка) и границы Цикла 3

1. **Дозакрыть обмер Старого дома `EH` (`17/20` проёмов `замер`):** после монтажа каркаса ГКЛ обмерить перегородки `Partition_03`–`05` и двери `Д5`–`Д7`; рулеткой перепроверить замеры с пометкой `medium` (`О9`, `Д2`) и подтвердить допущение по перегородке кухня — душевая. После каждой правки — полный автопересчёт `dream_home.ifc`, `PKG_01`–`PKG_04`, `STEP/DXF 1:1` и `Master_Budget_KRK001.xlsx`.
2. **Официальные PDF-паспорта:** загрузить паспорта выбранного газового котла `28 кВт` и БКН в `Intake → equipment_datasheets` (автосброс `.datasheet_rag_cache.json`).
3. **Закупка (RFQ) и Sign-Off:** собрать КП по `01_TZ_and_RFQ` всех 4 пакетов, пройти приёмку `Red Zone` профильными инженерами и перевести пакеты в зелёный статус `УТВЕРЖДЕНО`.
4. **Трек В — рабочий цикл правки (решение владельца `2026-12-20`):** замечания с привязкой к месту и «чей ход», экран «Сегодня», предложение «было → станет» с решением. Утверждённый макет интерфейса: claude.ai artifact «Karkas Desk — редизайн интерфейса». Готово: шаг 1 — замечания (SQLite `02_WORK_IN_PROGRESS/issues/`, вне Git и вне отката пересборки, резервировать отдельно), булавки и постановка на плане; шаг 2 — экран «Сегодня» (ждёт вас / вы ждёте других / что изменилось) и меню «Сегодня · Модель · Документы · Замечания». Сканы LiDAR помечаются `demo` и `applied_at`. Дальше: шаг 3 — карточка элемента и предложение, привязанное к замечанию; шаг 4 — сценарий телефона.
5. **Проба `@pascal-app/editor` `1.1.6` (`2026-12-20`):** собирается в Vite (`target: esnext`) с подменой `next/image` и трёх модулей `next/dist/shared/lib/*`; сцена грузится/сохраняется через `onLoad`/`onSave` хоста. `@pascal-app/ifc-converter` переносит окна и двери `dream_home.ifc` точно, но стены — нет: генератор IFC не пишет `IfcMaterialLayerSetUsage`, ось стены и `IfcSpace` (толщина берётся по первому слою 20 мм, помещений 0). Каталог: 111 предметов, 4 светильника, розетка, выключателя нет. Модели (Supabase), иконки (`editor.pascal.app`), `iconify`, `jsdelivr`, шрифты — внешние, для закрытого контура нужно зеркало. v2-раскладка требует собрать панели «Построить/Обставить» на стороне хоста.
6. **Отложено до Цикла 3 (`v0.3`) — не реализовывать в `v0.2`:** `DocuSeal` (отдельный AGPL-сервис), клиентский Magic-Link портал.
