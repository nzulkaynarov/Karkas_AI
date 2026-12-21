# AGENTS.md — Engineering Orchestrator & Bootstrap Spec

> **Role:** Principal Systems Engineer (ГИП) & Automation Orchestrator.
> **Standard:** Open `AGENTS.md` + `agentskills.io` (Progressive Disclosure) + ISO 19650 CDE.
> **OS Support:** macOS, Linux, Windows (auto-detected at runtime).

---

## 1. Source of Truth & Conflict Resolution (Strict Hierarchy)

To prevent hallucination and context rot, this repository uses a **3-layer truth hierarchy**:

1. **`docs/CURRENT_CYCLE.md` (Active Scope / MVP 80/20) — HIGHEST PRIORITY.**
   - Defines what is built *now*, active metrics, Stage-Gate criteria, and strict **Anti-Goals**.
   - Must be read before planning any feature or architectural change.
2. **`docs/MANIFESTO.md` (North Star Architecture) — STRATEGIC REFERENCE.**
   - Defines the 7 principles, target stack, export matrix, Poka-Yoke UX, and Red Zone boundaries.
   - **Progressive Disclosure Rule:** Never load all 14 chapters at once. Read *only* the exact chapter referenced by the active skill.
3. **`AGENTS.md` (Operational Orchestrator) — EXECUTION CONTRACT.**
   - Defines commands, bootstrap protocol, verification loops, and permission boundaries.
4. **`docs/ECOSYSTEM_INTEGRATION_SPEC.md` — ECOSYSTEM REFERENCE.**
   - Defines approved external open-source modules (`Pascal`, `pdf2takeoff`, `WireViz`, `Paperless-ngx`, `DocuSeal`, `n8n + Faster-Whisper`), Boundary Contract, and phased rollout.
5. **`docs/PROJECT_MEMORY.md` — OPERATIONAL MEMORY & ARCHITECTURE LEDGER.**
   - Records verified milestones, host CAD/AI runtime paths, package/budget snapshots, and standing owner rules across all agents.
6. **`docs/PROCESS.md` — REFERENCE PROCESS (owner's rule `2026-12-21`).**
   - The one process for an object of any scale: eight stages `0–7` with gates (Обращение → Задание → Концепция → Проект → Документация и договор → Стройка → Сдача → Гарантия), one work cycle of eight steps (Задание → Исходные → Работа → Результат → Расчёт → Проверка → Пакет → Подпись), and the rule that the firm never approves itself: inside the firm a result is admitted, the stage result and a control point are signed from outside (client, independent control, expertise, state body) on the package the portal assembles.
   - **On process questions** (stages, gates, steps, who admits and who signs) it overrides `docs/MANIFESTO.md`, `docs/design/DESIGN_CODE.md` and `docs/WORK_PLAN.md`. Scope and timing stay with `docs/CURRENT_CYCLE.md`.
   - The step-by-step way there is `docs/WORK_PLAN.md` (third edition, approved by the owner `2026-12-21`, Cycle 3 active). Until a Cycle 3 package is built, its part of the portal still runs the earlier model (six-step assignments, the former stage names, approval by the ГИП) described in section 2b: do not treat that as the target, and do not add new features on the old model.
   - Superseded documents live in `docs/archive/` and are not to be worked from.

**Conflict Rule:** If a capability from `docs/MANIFESTO.md` falls under **Anti-Goals** or **Deferred** in `docs/CURRENT_CYCLE.md`, **implementation is forbidden**. Stop immediately and report the scope conflict to the user.

---

## 2. Executable Commands (Run Verbatim)

```bash
# Environment & Dependencies (uv)
uv sync                                         # Install/sync Python 3.11+ deps
uv run ruff format --check .                    # Check Python formatting
uv run ruff check .                             # Lint all scripts & tests
uv run pytest -q                                # Run full verification suite
uv run pytest tests/test_repo_integrity.py -q   # Fast structure, docs & safety check

# Deliverables, Master Budget & QA
uv run python scripts/build_deliverable.py --pkg <PKG_NAME> --version <v1.0>
uv run python scripts/verify_bom.py --file <path.xlsx>
uv run python scripts/build_master_budget.py

# Frontend & E2E (Playwright)
pnpm --dir web typecheck && pnpm --dir web test && pnpm --dir web build
pnpm --dir web test:e2e

# Persistent Service (systemd --user)
systemctl --user status karkas-desk.service --no-pager
systemctl --user restart karkas-desk.service
```

### 2b. Verified Host Runtimes (Linux Server — Do Not Duplicate)
- **Karkas Desk Portal:** `systemd --user karkas-desk.service` (`0.0.0.0:8090`, Tailscale `http://100.65.202.127:8090`, LAN `http://192.168.88.241:8090`, `Linger=yes`). Runs from this checkout without auto-reload: restart it after backend changes (`start_desk.sh` rebuilds a stale SPA).
- **Record store (PostgreSQL, since `2026-12-21`):** own container `karkas-postgres` (`docker/docker-compose.db.yml`, pgvector/pg17, loopback `127.0.0.1:5434`, data `/data/karkas_ai/postgres`, 1 GB memory cap), URL in `.env` → `KARKAS_DATABASE_URL`. Code: `src/karkas_ai/db/` (SQLAlchemy 2.0 Core + psycopg 3); schema only through Alembic (`migrations/`, `uv run alembic upgrade head`, run by `start_desk.sh` on every start). Issues moved from SQLite with `scripts/migrate_issues_to_postgres.py` (ids kept, row-by-row check); the old file stays as `issues.sqlite3.migrated`. Tests use the `karkas_test` database (never the working one; CI has its own PostgreSQL service). Backup: `systemd --user karkas-issues-backup.timer` (daily 03:30) runs `scripts/backup_issues.py` → `/data/backups/karkas_ai/records/` (pg_dump custom format via `docker exec` + issue attachments, last 30 kept).
- **Portal sections (plan package 2.3, `2026-12-21`):** layout «Рабочее место» (`web/src/components/layout.tsx`): «Мои дела» (`/`), then the object's sections «Обзор» (`/overview`), «Модель» (`/model`, tabs 3D · План · Фото · Ведомость по модели · Свои модели), «Документы» (`/documents`, a package at `/documents/<PKG>`), «Замечания» (`/issues`), «Исходные» (`/source`: паспорт, обмеры и модель дома, фото участка, паспорта оборудования). Each thing lives in one place; the former addresses (`/intake`, `/plan`, `/packages`, `/documents?pkg=`, `/model?scan=`) redirect. The ИИ-ГИП opens from «Поручить ИИ-ГИП или спросить» in the top bar of every page.
- **Object stage (plan packages 2.13, 3.1, 3.3, `2026-12-21`):** the stages are the eight of the reference process, numbered `0–7` (`intake` Обращение, `brief` Задание, `concept` Концепция, `project` Проект, `documents` Документация и договор, `build` Стройка, `handover` Сдача, `warranty` Гарантия); each stage in the object template names its `outcome`, its outside `signed_by` (keys of the template's `signers`) and its `package`. Stage names live in the template only (`tests/test_object_template.py` fails on a stage name written into code). Records keep the key they were written with: a stage's `former` keys (`idea`, `survey`, `agreement`, `preparation`) read as the stage it is now, with the old name in the history. The object's stage is a record of moves (`services/object_stage.py`, table `object_stage_events`); the gates to leave each stage come from the object template (`gates`) and are checked by code, each failing gate links to what fails it. The last gate of every stage but the last is `outcome_signed`: the ГИП sends the stage package from «Ворота» (`/gates/<stage>`, `services/stage_package.py`) only when every other gate holds; the version is frozen (files + SHA-256 in `stage_packages`, migration `0013`, an inventory PDF with QR in `02_WORK_IN_PROGRESS/stage_packages/`), each outside party signs it or returns it with notes (a return opens an issue) through the `signatures` table, a file changed since makes it stale. A reviewer member (access `reviewer`, plan package 3.5) reads everything but writes only issues, input confirmations and their own decision (`auth.access_allows`); packages waiting for a person's signature, or for one they enter, are `GET /api/object/awaiting-signature` («Мои дела») and a one-time «Пакет ждёт вашей подписи» notification; a return carries norm, place and deadline into the issue. When every party has signed, code moves the object to the next stage (the history names who signed); there is no manual move. A package release records the hashes of the base models (`package_meta.json` → `sources`) for the «packages fresh» gate.
- **Pilot on the reference stages (plan package 3.10, decision Р16, `2026-12-21`):** `scripts/transfer_pilot_stage.py --to <stage> [--apply]` writes one record per gate passed before the rule («Ворота закрыты до введения правила, 21 декабря 2026»), once, signing nothing. The pilot `KRK-001` was moved to «Концепция» after a records backup; its gate 2 closes only by the client's signature entered in the portal with proof. After any change to an object template restart `karkas-desk.service`: the running process reads the template from disk, and an older process refuses gate kinds it does not know.
- **Object class and estimate accuracy (plan package 3.6, `2026-12-21`):** the passport carries floor area, floors, height and the class; code proposes the class from `templates/objects/classes.json` (limits are data, «Нужно проверить по нормам»), the ГИП confirms it once on the first stage (`PUT /api/object/class`), and without `KARKAS_OBJECT_TEMPLATE` the confirmed class picks the template (`services/object_class.py`; default private house; `light_structure.json` is data). The estimate accuracy class is computed from the records (`services/estimate_accuracy.py`) and returned with `/api/budget`; every sum on screen carries it; the gate `estimate_class` takes the needed class from the stage's `estimate_class` in the template.
- **Norms as data (plan package 3.9, decision Р17, `2026-12-21`):** the template's `norms` (text, stage, `ref`, status «Проверено» only with a reference, else «Нужно проверить по нормам») are what the law asks for the class; an assignment names its `norm`. The gate `norms_verified` waits while any norm of the stage is unchecked, so such a condition is never done by itself. Control points (six on «Стройка» of the private house) are assignments signed by `control`; only a lawyer's answer turns a norm to «Проверено», by editing the template (data, not code).
- **Assignments (plan packages 2.6, 3.2, `2026-12-21`):** every piece of work is an assignment of the eight steps of the reference process — Задание → Исходные → Работа → Результат → Расчёт → Проверка → Пакет → Подпись («Задания», `/tasks`, a task at `/tasks/<id>`). Code: `services/task_store.py`, tables `tasks`, `task_results`, `task_events`, `signatures` (migrations `0002`, `0012`). Inside the firm a result is admitted (state `approved`, «Допущено»), never by its author or the party they enter for; the assignment's `signed_by` says who signs step 8 from outside: a key of the template's `signers` (state `signing` → `signed`, «Подписано»), `stage` (signed with the stage result, package 3.3) or `none` (internal work, ends at step 6; every ИИ-ГИП assignment). An outside party signs under their own sign-in (a reviewer) or is entered for (the client, no access) by their proxy or the ГИП with how/when it came and a proof file (`POST /api/tasks/<id>/sign`, proof in `02_WORK_IN_PROGRESS/signatures/<id>/`, in the daily records backup); «Команда» marks who signs as which party (`team_members.signs_as`, only access reviewer/client/none). No member of the firm can sign. Stages and the assignments each stage issues come from the object template `templates/objects/private_house.json` (`KARKAS_OBJECT_TEMPLATE`, `services/object_template.py`): the ГИП issues a stage's assignments from it with one button, or his own to any party. The assignee confirms receiving the inputs at their versions (passport, house model, a package, another assignment's approved result); a result is a version of files in `02_WORK_IN_PROGRESS/tasks/<id>/v<N>/` (outside Git, in the daily records backup); calculation checks it (`result_files`, `inputs_current`, `pdf_readable`, `bom_formulas`) and passes the move to the approver only when all pass; admission re-runs the checks. Done results (admitted, or signed when signed from outside) show in «Документы» → «Результаты заданий» with who made, who entered, who admitted and who signed. Assignments are internal: the client (guest) does not see them.
- **ИИ-ГИП desk and instructions (plan package 2.10, `2026-12-21`):** «ИИ-ГИП» in the rail (`/ai`, foreman+). An instruction (free text, or a frequent one from `ai_instructions` of the object template, each with its kind `reference`/`work`/`heavy`/`fast`) is an assignment to the party `ai:gip`, approved by whoever gave it (`services/ai_desk.py`, `POST /api/ai/assignments`). The ИИ-ГИП confirms the inputs at their versions, asks the model of that kind through `llm_gateway` and hands in `answer.md` with its sources as a result version; the usual checks run; a return for rework makes it prepare the next version; an unavailable gateway leaves it waiting with the reason and a «Повторить». Nothing in the object's data changes (`tests/test_ai_desk.py`). An assignment from a frequent instruction keeps `template_key` `ai:<key>`; the admitted «Черновик отчёта стадии» (`stage_report`) enters the gate package as «Отчёт об увязке разделов», marked «Черновик ИИ-ГИП» (`tests/test_ai_gip_process.py`). Standing instructions (plan packages 2.11, 3.8, «ИИ-ГИП» → «Постоянные поручения»): the template's `ai_routines` run by themselves on an event or daily, only on the stages they name (`stage`: a key, a list or `*`) (`services/ai_routines.py`, a server-side poll every `KARKAS_AI_ROUTINES_INTERVAL_S`, one run per event); each makes an ИИ-ГИП assignment approved by the template's approver, except what changes nothing (the summary of the day, draft photos); the ГИП switches each on or off. The system prompt is `templates/prompts/gip_system.txt` filled from the project passport and the template's stages (`services/ai_prompt.py`; the ИИ-ГИП neither admits nor signs), versioned in Langfuse as `karkas-gip-system`; the approve/return decision is a Langfuse score `approved` on the call's trace. Model names never show on screens.
- **Issues: who closes, deadlines, whom the move goes to (plan package 3.7, `2026-12-21`):** an issue is closed or reopened only by its author (`issues.author_party`) or the ГИП; whoever holds the move marks it `fixed` («Устранено, ждёт проверки») and the move returns to the author. Due date and «влияет на цену / срок» (migration `0014`) are set by the author or the ГИП; an overdue issue gets one reminder per due date. A move goes only to a party a person answers for (`/api/issues/parties` lists only those; anything else is 409). «Ход перешёл ко мне» cannot be switched off. Admission time and rework with its reason: `GET /api/tasks/metrics`.
- **Notifications (plan package 2.14, `2026-12-21`):** «Уведомления» (`/notifications`, the bell in the top bar). One message per event to each person it concerns (the move came to you, a decision on your issue, a new version of your section's documents, the summary of the day), found by a server-side poll (`services/notifications.py`, every `KARKAS_NOTIFICATIONS_INTERVAL_S`) that compares with what it last saw, so every path that moves the ball is covered; tables `notifications`, `notification_prefs`, `notification_marks`, `ball_moves` (the «answered within 24 hours» measure). Telegram (Р10) goes through the object's bot (`KARKAS_TELEGRAM_BOT_TOKEN` + `KARKAS_TELEGRAM_BOT_NAME` in `.env`, links to `KARKAS_PORTAL_URL`); a person binds their chat with a one-time link. Without a bot — portal only.
- **Photos and takeoff of the Pascal model:** on «Модель», tabs «Фото» and «Ведомость по модели» next to «3D» (`web/src/components/PascalWork.tsx`). Both read the master project on the server (`services/pascal_scene.py`): its scene from Pascal's API, and photo views derived from it (the plot from the air, the house from the street, each room from inside). A photo (`POST /api/pascal/photos`, ГИП/прораб) is one job: the stock editor's own «Export GLB» in headless Chromium (`web/scripts/pascal-export-glb.cjs`, Node from `KARKAS_NODE_CMD`, else PATH, else the newest `~/.nvm`), then `scripts/render_furnish_photo.py` in headless Blender (`fast` = EEVEE/GPU, `high` = Cycles/CPU); photos are D05 drafts in `02_WORK_IN_PROGRESS/D05_Visuals_Landscape/furnish_photos/` (outside Git). The takeoff by trade (`GET /api/pascal/takeoff`, `.xlsx` with the ЧЕРНОВИК stamp) is `services/furnish_takeoff.py` over the same scene, with Russian catalog names from `src/karkas_ai/pascal_catalog/`. The former «Обставить» page (`/furnish`, our own editor build) is gone: its address redirects to `/model`.
- **Own 3D models in the Pascal project:** the ГИП uploads GLB/OBJ/FBX/STL/PLY on the same panel («Свои модели», `POST /api/pascal/models`; everyone lists and downloads the prepared GLB). A queued job runs `scripts/prepare_pascal_model.py` in headless Blender (units → metres, join, weld, Decimate to `KARKAS_PASCAL_MODEL_MAX_TRIANGLES`, texture → mean colour, base at the origin), then `services/pascal_models.py` puts it into the master project through the Pascal MCP (`services/pascal_mcp.py`, shared with the build scripts) as one `imported-mesh` node (`metadata.kind = karkas-own-model`, `ifcType` IfcFurnishingElement) at the chosen room's centre on its floor. Not a catalog item on purpose: the stock viewer fetches item models from Pascal's own asset host, so an uploaded item would show only in the editor. Files and records: `02_WORK_IN_PROGRESS/D01_Architecture_Layout/pascal/models/` (outside Git). The takeoff counts them under furniture.
- **Pascal needs a secure page:** the Pascal editor and viewer build walls/floors/openings only on `https://` or `http://localhost`; over plain `http://<LAN or Tailscale IP>` the scene stays empty (missing `crypto.subtle` and Pascal's http-only-for-localhost asset check). The service therefore also listens on https (`KARKAS_HTTPS_PORT=8443`, `scripts/serve_desk.py`, same process) with a certificate from its own CA (`services/local_tls.py`, keys in `~/.local/share/karkas-desk/tls`, outside Git; devices install `/karkas-ca.crt` once to stop the browser warning): `https://192.168.88.241:8443`. Over http the «3D» tab of «Модель» shows a notice with a link to the https address. E2E defaults to `127.0.0.1`: run it as people reach the portal with `PLAYWRIGHT_BASE_URL=https://192.168.88.241:8443 pnpm --dir web test:e2e`. Served files: PDF/images open in place (`inline`), the rest download.
- **Stock Pascal editor (`systemd --user karkas-pascal.service`):** the official Pascal runtime, unchanged (`scripts/start_pascal.sh` → `web/node_modules/.bin/pascal start`, CLI pinned in `web/package.json` with the editor packages), loopback `127.0.0.1:3211`, `PASCAL_AUTH=proxy`, projects in `~/.pascal/data/pascal.db` (every write is a revision). People reach it only through the portal gateway (`services/pascal_gateway.py`, `KARKAS_PASCAL_PORT=8444`, same process and certificate as the portal): the portal sign-in decides (an `.env` token or a team member's link session) — ГИП and the lead of a section marked `edits_model` in the object template (design: furniture, light, finishes) get the whole editor, everyone else only the project's viewer (`/embed/<KARKAS_PASCAL_PROJECT>`, shown on «Модель» → «3D»). The master project is `yangibazar`; agents edit it through the Pascal MCP (`.mcp.json`). The portal's full rebuild (and a ГИП's decision on a size issue) rebuilds its house last in the same transaction (`services/pascal_house.py`): furniture (`item`) and own models are carried over, a piece whose wall is gone is reported, a failure puts the project back, and `pascal/house_build.json` records the source hashes (freshness: «дом в проекте Pascal») and `shell`, the fingerprint of the house's sizes: the design assignment's `model_sizes` check fails when walls or openings were changed in the editor. Room views of the design assignment and the client showing: `services/room_views.py` («Модель» → «Виды», «Материалы»; plan package 2.9). The ИИ-ГИП never changes a size: from the talk it opens an issue with a «было → станет» proposal. By hand: `uv run python scripts/pascal_build_eh.py --scene yangibazar` (same steps; clears the project, builds the EH with Pascal's own commands from `eh_table.csv` + roof form from `dream_home.ifc`, then puts back the plot around it — NH, SB, landscaping from `yangibazar.ifc` — as one reference `imported-mesh`, `scripts/build_pascal_context.py`). Pascal's storey height runs from the level base, not from the raised floor: the build sets it to wall body + Pascal's default floor top, or wall tops come out 50 mm low. Its viewer link must stay on (Share → Public link, or `POST /api/scenes/<id>/share {"shared": true}` on loopback).
- **Access control:** token roles `gip` / `foreman` / `guest` in `.env` → `KARKAS_AUTH_TOKENS` (`role:Name:token;...`, file mode `600`); policy in `src/karkas_ai/services/auth.py` (default-deny). Everyone else is team data (plan package 2.7, «Команда», `services/team.py`): five access levels map onto these roles, a member signs in by a single-use personal link (`/join/<link>`, 7 days) that opens a 30-day device session; only hashes are stored. Only `/api/health`, `/api/status/*` and the printed-QR page `/status/*` are public. «Утверждено» on a document comes only from an outside signature (decision Р14, plan package 3.4): the ГИП admits the current draft (`POST /api/packages/<PKG>/admit`, nothing stamped), the admitted documents go into the stage package, and when the stage result is signed code re-stamps them «Утверждено» from the kept unstamped sheets (`03_DELIVERABLES/<PKG>/.sources/`, outside Git) and records who signed; any approved build without a recorded signature is refused (portal 409, `build_deliverable.py --approved` exit 1). `KARKAS_AUTH_DISABLED=true` is for local dev only.
- **Base Geometry Lock in code:** API actions that rebuild `01_BASE_GEOMETRY` (full rebuild, LiDAR apply, AI opening edits) return `428` unless the ГИП sends `confirm_base_geometry=true` (UI confirmation dialog).
- **Transactional rebuilds:** `refresh_eh_derived_artifacts` runs inside `services/rebuild_tx.py` (process + file lock, snapshot of `01`–`04`, rollback incl. new `99_ARCHIVE` batches on failure). Wrap any new multi-step rebuild script in `run_rebuild_transaction`.
- **CI:** `.github/workflows/ci.yml` runs ruff, pytest, tsc, vitest and the SPA build on every push to `main` (FreeCAD/Blender tests skip on CI). E2E (`pnpm --dir web test:e2e`) runs locally against the live service and logs in with the `foreman` token from `.env`.
- **FreeCAD B-rep / STEP (`26.3.0`):** `/data/luna-cad/runtime/freecad/usr/bin/freecadcmd <script.py>` (`Part`, `Mesh`).
- **`dh_engine` (`Python 3.13.18`):** `/data/luna-cad/runtime/freecad/usr/bin/python` via `scripts/run_dh_engine.py` (`ifcopenshell`, `shapely`, `matplotlib`).
- **Graphviz `dot` (`WireViz`):** `/data/luna-cad/runtime/freecad/usr/bin/dot`.
- **Blender `5.3` headless:** `/data/luna-cad/runtime/blender/blender -b --factory-startup`. GPU: AMD Radeon RX 580 (8 GB, Mesa RADV/radeonsi): EEVEE renders on it (1080p in ~5–10 s); Cycles has no device for Polaris (HIP needs RDNA) and runs on the CPU (i5-10400, 1080p in ~2 min).
- **Site composite (freshness):** `preview.glb`, `views/{front,top,side,iso}.png` and `scene_inventory.json` in `01_BASE_GEOMETRY` are the whole plot with the LiDAR EH (`uv run python scripts/build_site_composite.py`; the EH rebuild runs it and re-renders D05). Each records the SHA-256 of `yangibazar.ifc` + `dream_home.ifc`; `services/site_freshness.py` flags stale ones (portal + `tests/test_site_freshness.py`). Any new artifact derived from the base models must record its sources the same way.
- **Host model gateway (verified `2026-12-21`, owned by the neighbouring LunaGPT stack — use it, do not reconfigure it):** LiteLLM proxy `lunagpt-gateway` on `http://127.0.0.1:4000` (also LAN and Tailscale), Langfuse `lunagpt-langfuse` on `http://127.0.0.1:3001`. Aliases: `luna-smart` (Claude Sonnet 5.5), `luna-pro` (Claude Opus 5.5), `luna-fast` (Gemini 3.5 Flash Lite), `luna-local` (`gemma4:e4b`), `luna-coder` (`qwen2.5-coder:7b`), `luna-embed` (`bge-m3`), `luna-voice` (Gemini TTS). **Owner's rule:** a local model only for reference lookups; everything else the ИИ-ГИП does goes to the external frontier models through this gateway. Karkas has its own gateway key `karkas-desk` in `.env` (`LITELLM_API_KEY`; models luna-smart/pro/fast/local/coder/embed only; 3 parallel requests, 30 per minute; no money budget set) and its own Langfuse project «Karkas Desk» (`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`), both issued `2026-12-21` with the owner's approval. Every model call goes through `services/llm_gateway.py` by kind of instruction — `reference` → `luna-local`, `work` → `luna-smart`, `heavy` → `luna-pro`, `fast` → `luna-fast` (settings `KARKAS_LLM_MODEL_*`, not code); no silent fallback to the local model for work/heavy/fast; each call is traced by `services/llm_trace.py` (Langfuse 2.x ingestion API, tags `client:karkas-desk`, `feature:<task>`, `class:<kind>`).
- **Shared host, queue and statuses:** the server also runs other stacks, so heavy jobs (`services/job_queue.py`) go `queued` (with `queue_position`) → `waiting_resources` (reason in `step_message`) → `running` → `succeeded`/`failed`. A job starts only when the 1-minute load per core, available memory and, for GPU jobs, free video memory allow (`services/host_resources.py`, `KARKAS_HOST_*`); after `KARKAS_HOST_RESOURCE_MAX_WAIT_S` it fails with the reason. EEVEE work (fast photos, full EH rebuilds that re-render D05) is `resource="gpu"` and takes turns on the one GPU gate with local-model answers; external model calls are capped at `KARKAS_LLM_EXTERNAL_PARALLEL` (= the key's limit).
- **Local Ollama (`http://127.0.0.1:11434`, SSD `/data/ollama/models`):** `gemma4:e4b`, `qwen3:8b`, `qwen2.5-coder:7b` (chat) and `bge-m3` (1024-dim RAG embeddings), always routed via `litellm`; reference lookups and embeddings only.
- **Playwright Chromium Cache:** `/home/umarbek/.cache/ms-playwright/chromium-1140/chrome-linux/chrome` (`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`).

---

## 3. Bootstrap Protocol (Trigger: "Run Bootstrap" / "Разверни проект")

When asked to bootstrap a new repository, execute **Phases 1–5** sequentially. Stop and ask before installing system-wide binaries (`uv`, `FreeCAD`, `Blender`).

### Phase 1: Repository & ISO 19650 Tree
Create directories (idempotent, never overwrite existing user data):
- `docs/` *(Contains `MANIFESTO.md` and `CURRENT_CYCLE.md` — if missing, prompt user to place exported `.md` files here before starting work)*
- `00_MASTER_CONTEXT/{inputs_measurements,site_photos,equipment_datasheets}`
- `01_BASE_GEOMETRY/` *(Read-Only for downstream domains)*
- `02_WORK_IN_PROGRESS/{D01_Architecture_Layout,D02_Electrical_Automation,D03_MEP_HVAC_Plumbing,D04_Custom_Fabrication,D05_Visuals_Landscape}`
- `03_DELIVERABLES/{PKG_01_Electrical,PKG_02_MEP_HVAC,PKG_03_Fabrication,PKG_04_General_Works}`
- `04_BUDGET_AND_PROCUREMENT/`
- `99_ARCHIVE/`
- `scripts/`, `tests/`, `skills/`

Create root files:
1. `CLAUDE.md` containing only `@AGENTS.md` (cross-tool bridge for Claude Code).
2. `.gitignore` ignoring `.venv/`, `__pycache__/`, `.pytest_cache/`, `*.FCBak`, `*.blend1`, `.DS_Store`, `Thumbs.db`, `.env`.
3. `00_MASTER_CONTEXT/project_passport.md` (template: Object Name, Location/Norms, Inputs, Constraints, Budget Cap).
4. `pyproject.toml` (`uv`-compatible, Python `>=3.11`, deps: `ezdxf`, `openpyxl`, `pandas`, `pypdf`, `qrcode[pil]`, `weasyprint`; dev deps: `pytest`, `ruff`).

### Phase 2: Cross-Platform MCP Configuration
Detect OS (`uname -s` / Windows PowerShell) and generate `.mcp.json` (and `.cursor/mcp.json` symlink/copy):
- **macOS / Linux:** use `"command": "uvx"` for `freecad-mcp` and `mcp-for-blender`.
- **Windows:** default to `"command": "cmd", "args": ["/c", "uvx", ...]` with a commented fallback using signed `"py", "-m"` for Smart App Control environments.
- Never hardcode absolute user paths or secrets in MCP configs.

### Phase 3: Modular Agent Skills (`agentskills.io` Standard)
Scaffold 4 portable skills under `skills/<skill-name>/SKILL.md` (YAML frontmatter `name`, `description` + concise steps + targeted chapter pointers to `docs/MANIFESTO.md`):
1. `skills/cad-closed-loop/SKILL.md` — FreeCAD/Blender MCP workflow enforcing **Closed-Loop Verification** (Bounding Box + 3 orthogonal & 1 isometric screenshots; `Restricted Mode`; zero Computer Use in CAD). *Ref: `docs/MANIFESTO.md` Ch. 2.2, 3.1, 10.5.*
2. `skills/mep-schematics/SKILL.md` — Draw.io XML generation (`Electrical IEC 60617`, `P&ID`, `Rack`) + Python load/hydraulics scripts outputting `.xlsx` with live formulas. *Ref: `docs/MANIFESTO.md` Ch. 7 (Steps 2–3), 10.3.*
3. `skills/deliverable-packager/SKILL.md` — Builds `03_DELIVERABLES/PKG_XX/` with 4 mandatory files: `01_TZ_and_RFQ.pdf`, `02_Drawings.pdf` (with version QR-code & `ЧЕРНОВИК` watermark if unapproved), `03_Schematics_Bindings.pdf`, `04_BOM_Spec.xlsx`. *Ref: `docs/MANIFESTO.md` Ch. 7 (Step 5), 10.4–10.5, 14.2.*
4. `skills/cross-discipline-audit/SKILL.md` — Mandatory impact analysis across `D01`–`D05`, RFC generation before modifying shared interfaces, and Red Zone checks. *Ref: `docs/MANIFESTO.md` Ch. 8, 12.1.*

### Phase 4: Executable Scripts & Verification Tests
Generate working Python code:
1. `scripts/build_deliverable.py` — CLI tool that stamps PDFs with version + QR-code (status/version URL) + optional `ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА` watermark, and archives previous versions to `99_ARCHIVE/`.
2. `scripts/verify_bom.py` — Validates `.xlsx` BOMs (no `#REF!`/`#VALUE!`, live `SUM` formulas present, zero negative quantities).
3. `tests/test_repo_integrity.py` — Pytest suite verifying:
   - All ISO 19650 directories and `docs/` exist.
   - `docs/MANIFESTO.md` and `docs/CURRENT_CYCLE.md` exist and are non-empty.
   - `AGENTS.md`, `CLAUDE.md`, `project_passport.md`, and all 4 `SKILL.md` files exist with valid frontmatter.
   - No secrets/API keys or `.env` files are tracked in Git.
   - `scripts/build_deliverable.py` and `scripts/verify_bom.py` pass dry-run tests.

### Phase 5: Finalize & Self-Test
1. Run `git init` (if not initialized) and `uv sync`.
2. Run `uv run ruff check . && uv run pytest -q`.
3. Fix any lint/test failures until 100% green.
4. Output a concise readiness report + next-step prompt for the user.

---

## 4. Standing Engineering Rules (Always Active)

- **Units:** Lengths strictly in `mm`, areas in `m²`, volumes in `m³`, power in `W/kW`, pressure in `bar/Pa`.
- **No Silent Assumptions:** Missing dimensions, norms, or datasheet specs must be requested from the user or explicitly tagged `[ASSUMPTION]`.
- **Base Geometry Lock:** Never edit `01_BASE_GEOMETRY/*` from downstream domains (`D02`–`D05`); reference as external link only.
- **Cross-Discipline First:** Before editing any shared point (outlets, plumbing, openings), compute and report impacts across `D01`–`D05` (autonomously under Owner Pre-Approval for drafts, always preserving `Base Geometry Lock` and `Red Zone` flags).
- **Red Zone (Human Sign-Off Mandatory):** Never certify structural/seismic calculations, gas systems, or final electrical safety (short-circuit/earthing). Flag them for licensed engineers.
- **Reference Process (owner's rule `2026-12-21`):** Any new work, screen or record follows `docs/PROCESS.md`: the same stages and steps for a light structure and a large building (the object class sets depth, never the steps), no separate process per participant, and no path by which a member of the firm signs a stage result or a control point.
- **Design First (owner's rule `2026-12-21`):** Before changing what people see in the portal (screens, layout, navigation, wording, colours, components), show the owner the design and start only after approval. All interface work follows the one approved design code in `docs/design/`; no per-screen ad-hoc layouts.

---

## 5. Permission Boundaries

| Tier | Allowed Actions |
| :--- | :--- |
| **Autonomous (Do Freely)** | Read context, run Python calculations, run `pytest`/`ruff`/`Playwright`, draft in `02_WORK_IN_PROGRESS/`, build **draft** packages (`ЧЕРНОВИК`) into `03_DELIVERABLES/`, archive superseded drafts to `99_ARCHIVE/`, and `git push origin main` (per Owner Pre-Approval `2026-12-19`). |
| **Ask First (Require Approval)** | Modify `01_BASE_GEOMETRY/` (`Base Geometry Lock`), switch packages to `УТВЕРЖДЕНО` (only through a recorded outside signature, decision Р14), certify `Red Zone` nodes, install system-wide binaries, change the portal interface (`Design First`: show the design, then build). |
| **Never Touch (Hard Block)** | Implement features forbidden by `docs/CURRENT_CYCLE.md`, commit credentials/tokens, run Computer Use (mouse clicks) inside CAD, overwrite approved deliverables without archiving to `99_ARCHIVE/`. |

> **Owner Pre-Approval Active (2026-12-19):** Draft builds into `03_DELIVERABLES/`, archiving to `99_ARCHIVE/`, and `git push origin main` are pre-approved for autonomous execution without pausing for confirmation. `Base Geometry Lock` (`01_BASE_GEOMETRY/`), Poka-Yoke `ЧЕРНОВИК` watermarks, `[ASSUMPTION]` tags, and `Red Zone` human sign-off remain strictly enforced.

---

## 6. Skills Index (Load On Demand)

- **3D/2D CAD & Visuals:** `skills/cad-closed-loop/SKILL.md` *(MANIFESTO Ch. 2.2, 3.1, 10.5)*
- **Electrical / HVAC / Plumbing Schematics:** `skills/mep-schematics/SKILL.md` *(MANIFESTO Ch. 7, 10.3)*
- **Contractor Packages (PDF + QR + BOM):** `skills/deliverable-packager/SKILL.md` *(MANIFESTO Ch. 7, 10.4–10.5, 14.2)*
- **Change Impact & RFC Audit:** `skills/cross-discipline-audit/SKILL.md` *(MANIFESTO Ch. 8, 12.1)*
- **2D/3D Layouts & LiDAR Scan-to-BIM (Pascal):** `skills/pascal-scene-workflow/SKILL.md` *(MANIFESTO Ch. 3.1, 12; ECOSYSTEM_INTEGRATION_SPEC Ch. 2)*