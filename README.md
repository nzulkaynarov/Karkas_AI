# Karkas AI (`Karkas Desk v0.2`)

ИИ-оркестратор инженерного проектирования и выпуска подрядных пакетов по стандарту **ISO 19650** (пилотный объект: **Дом мечты в Янгибазаре, `KRK-001`**).

- **Цикл:** `Цикл 2 — v0.2` (Трек А завершён `2026-12-19`, активен полевой Трек Б).
- **Живой портал (`systemd --user`):** `http://100.65.202.127:8090` (Tailscale) · `http://192.168.88.241:8090` (LAN).
- **Оперативная память и стек:** [docs/PROJECT_MEMORY.md](docs/PROJECT_MEMORY.md) · **Скоуп цикла:** [docs/CURRENT_CYCLE.md](docs/CURRENT_CYCLE.md) · **Экосистема:** [docs/ECOSYSTEM_INTEGRATION_SPEC.md](docs/ECOSYSTEM_INTEGRATION_SPEC.md) · **Правила агентов:** [AGENTS.md](AGENTS.md).

## 1. Структура репозитория (ISO 19650)

| Путь | Назначение |
| :--- | :--- |
| `00_MASTER_CONTEXT/` | Паспорт объекта (`project_passport.md`), исходные обмеры (`inputs_measurements/`), фото (`site_photos/`), паспорта оборудования (`equipment_datasheets/`). |
| `01_BASE_GEOMETRY/` | Эталонная геометрия (**Read-Only** для `D02`–`D05`): `yangibazar.ifc`, `dream_home.ifc`, `base_shell.FCStd`, `preview.glb`, `preview_eh.glb`. |
| `02_WORK_IN_PROGRESS/` | Рабочие домены: `D01_Architecture_Layout` (`dh_engine`), `D02_Electrical_Automation` (`WireViz`), `D03_MEP_HVAC_Plumbing`, `D04_Custom_Fabrication` (`STEP` + `DXF 1:1`), `D05_Visuals_Landscape` (`Blender 1080p`). |
| `03_DELIVERABLES/` | Стандартизированные подрядные пакеты `PKG_01`–`PKG_04` (4 файла в каждом: ТЗ/RFQ, Чертежи с QR, Схемы/привязки, BOM с живыми формулами). |
| `04_BUDGET_AND_PROCUREMENT/` | Сводная смета `Master_Budget_KRK001.xlsx` и `budget_summary.json` (без двойного счёта проёмов `OP-*`). |
| `99_ARCHIVE/` | Неизменяемый архив предыдущих ревизий пакетов и базовой геометрии. |
| `src/karkas_ai/` & `web/` | Бэкенд `FastAPI` + фронтенд `React 19 / Vite / Tailwind / @pascal-app/viewer` (`Split-Screen` на 4 шага + ИИ-ГИП + `RoomPlan LiDAR` + гибридный RAG `Docling / bge-m3`). |
| `scripts/` & `skills/` | Утилиты сборки/проверки (`build_deliverable.py`, `verify_bom.py`, `build_master_budget.py`, `run_dh_engine.py`, `render_views.py`) и 5 модульных скиллов (`.agents/skills.json`). |
| `deploy/systemd/` & `docker/` | Юнит постоянного запуска `karkas-desk.service` и опциональные изолированные профили `Paperless-ngx` / `n8n + Faster-Whisper`. |

## 2. Текущий статус пакетов `KRK-001` (все в статусе `ЧЕРНОВИК`, пересчитаны по LiDAR-обмеру `2026-12-19`)

| Пакет | Версия | Готовность | Оч.1 EH, USD | Оч.2 План, USD | Итого, USD |
| :--- | :---: | :---: | ---: | ---: | ---: |
| `PKG_01_Electrical` | `v1.2` | `100%` | `$2,413.10` | `$2,271.00` | `$4,684.10` |
| `PKG_02_MEP_HVAC` | `v1.1` | `100%` | `$6,841.20` | `$602.00` | `$7,443.20` |
| `PKG_03_Fabrication` | `v1.2` | `100%` | `$11,569.40` | `$310.00` | `$11,879.40` |
| `PKG_04_General_Works` *(без `OP-*`)* | `v1.2` | `100%` | `$12,912.40` | `$0.00` | `$12,912.40` |
| **Сводно с резервом 15%** | — | **`4/4`** | **`$38,796.51`** | **`$3,660.45`** | **`$42,456.96`** |

## 3. Команды разработки, проверок и эксплуатации

```bash
# Python / Backend
uv sync
uv run ruff format --check . && uv run ruff check . && uv run pytest -q
uv run python scripts/build_master_budget.py
uv run python scripts/verify_bom.py --file 04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx

# Frontend / E2E (Playwright)
pnpm --dir web typecheck && pnpm --dir web test && pnpm --dir web build
pnpm --dir web test:e2e

# Постоянный сервис systemd --user
./scripts/install_systemd_user.sh
systemctl --user status karkas-desk.service --no-pager
systemctl --user restart karkas-desk.service
```

Конфигурация окружения описана в [`.env.example`](.env.example). Реальные секреты хранятся только в локальном `.env` (игнорируется Git).

### Доступ к порталу

- Вход по персональному токену: роли **ГИП** (сборка, утверждение, базовая геометрия), **прораб / мастер** (RFC, загрузки, обмер, ИИ-чат), **гость** (только просмотр). Токены — в `.env` (`KARKAS_AUTH_TOKENS`, шаблон в `.env.example`).
- Страница проверки QR-кода `/status/<пакет>/<версия>` открывается без входа.
- Действия, перезаписывающие `01_BASE_GEOMETRY/`, требуют отдельного подтверждения ГИПа в диалоге; пересборка при сбое откатывается целиком.

## 4. Ключевые ограничения безопасности (Poka-Yoke & Red Zone)

- До перевода проёмов в `eh_table.csv` в статус `замер` (сейчас `17/20`; 3 двери в невозведённых перегородках ГКЛ — `предварительно`) раскрой окон, дверей и кухни `PKG_03` заблокирован меткой `ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА`.
- Узлы **Red Zone** (газовый котёл `28 кВт`, дымоход/вентиляция `Ø150`, САКЗ, дверь котельной `Д3 ≥ 250 см²`, опрессовка ТП `6 бар`, заземление `R ≤ 4 Ом`, УЗО `10 мА`, несущие конструкции) требуют обязательной приёмки лицензированными инженерами.
