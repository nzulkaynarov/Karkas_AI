"""The object's stage and the gates to leave it (plan packages 2.13, 3.1).

The move button stays closed while a gate fails, and every failing gate links to the thing
that fails it. Gates come from the object template; code checks them.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import object_stage, task_store
from karkas_ai.services.auth import required_role
from karkas_ai.services.object_template import load_template
from karkas_ai.services.site_freshness import current_sources

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
TOKENS = f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Прораб Бахтиёр:{FOREMAN_TOKEN}"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
PACKAGES = ("PKG_01_Electrical", "PKG_02_MEP_HVAC", "PKG_03_Fabrication", "PKG_04_General_Works")
SLOTS = (
    "01_TZ_and_RFQ_v1.4.pdf",
    "02_Drawings_v1.4.pdf",
    "03_Schematics_Bindings_v1.4.pdf",
    "04_BOM_Spec.xlsx",
)


def _object(tmp_path: Path, passport: str = "- **Object Name:** Дом у реки\n") -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        f"# Паспорт\n\n{passport}", "utf-8"
    )
    (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("house v1", "utf-8")
    return Settings(
        repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False, object_template=TEMPLATE
    )


FULL_PASSPORT = "".join(
    f"- **{label}:** {value}\n"
    for label, value in (
        ("Object Name", "Дом у реки"),
        ("Project Code", "KRK-009"),
        ("Project Owner / Architect (ГИП)", "Алишер Юсупов"),
        ("Location / Region", "Ташкентская область"),
        ("Building & Engineering Standards", "ШНК 2.08.01"),
        ("Total Budget Cap", "55 000 $"),
    )
)


def _ctx(cfg: Settings) -> task_store.TaskContext:
    return task_store.TaskContext(
        wip_dir=cfg.wip_dir,
        master_context_dir=cfg.master_context_dir,
        base_geometry_dir=cfg.base_geometry_dir,
        deliverables_dir=cfg.deliverables_dir,
        template=load_template(TEMPLATE),
    )


def test_the_move_is_closed_until_the_gate_holds_and_then_recorded(tmp_path: Path) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        stage = client.get("/api/object/stage", headers=FOREMAN).json()
        assert stage["current"] == "intake" and stage["next"] == "brief"
        assert [s["number"] for s in stage["stages"]] == list(range(8))
        assert stage["stages"][0]["signers"] == ["Заказчик"]
        assert stage["can_change"] is False  # only the one who leads the object moves it
        (gate,) = stage["gates"]
        assert gate["key"] == "passport_filled" and gate["state"] == "wait"
        assert "код" in gate["detail"]
        assert gate["links"] == [{"label": "Паспорт", "to": "/source?tab=passport"}]
        assert stage["can_advance"] is False

        refused = client.post("/api/object/stage", headers=GIP, json={"to": "brief"})
        assert refused.status_code == 409 and "Паспорт объекта заполнен" in refused.json()["detail"]
        assert (
            client.post("/api/object/stage", headers=FOREMAN, json={"to": "brief"}).status_code
            == 403
        )

        (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
            f"# Паспорт\n\n{FULL_PASSPORT}", "utf-8"
        )
        ready = client.get("/api/object/stage", headers=GIP).json()
        assert ready["can_advance"] is True and ready["can_change"] is True
        skip = client.post("/api/object/stage", headers=GIP, json={"to": "project"})
        assert skip.status_code == 409  # only the next stage

        moved = client.post(
            "/api/object/stage", headers=GIP, json={"to": "brief", "note": "Паспорт готов"}
        )
        assert moved.status_code == 200, moved.text
        body = moved.json()
        assert body["current"] == "brief"
        assert [s["state"] for s in body["stages"][:3]] == ["done", "current", "next"]
        assert body["history"][0]["by_name"] == "Алишер Юсупов"
        assert body["history"][0]["from_stage"] == "intake"

        # The survey's gates: its assignments are not issued yet, there are no measurements.
        gates = {g["key"]: g for g in body["gates"]}
        assert gates["tasks_approved"]["state"] == "wait"
        assert {"label": "Выдать задания стадии", "to": "/tasks?tab=stage:brief"} in gates[
            "tasks_approved"
        ]["links"]
        assert gates["openings_measured"]["links"][0]["to"] == "/source?tab=measurements"
        assert body["can_advance"] is False

        # The ИИ-ГИП reads the same stage.
        desk = client.get("/api/ai/desk", headers=GIP).json()
        assert desk["stage_label"] == "Задание"

    assert required_role("GET", "/api/object/stage") == "foreman"
    assert required_role("POST", "/api/object/stage") == "gip"


def test_project_gates_link_to_what_fails_them(tmp_path: Path) -> None:
    cfg = _object(tmp_path, FULL_PASSPORT)
    with TestClient(create_app(cfg)) as client:
        issue = client.post(
            "/api/issues",
            headers=GIP,
            data={"title": "Перемычка над О8", "red_zone": "true"},
        ).json()
        ctx = _ctx(cfg)
        gates = {g.key: g for g in object_stage.check_gates(ctx, "project")}

        assert gates["no_open_issues"].state == "wait"
        assert gates["no_open_issues"].links[0].to == f"/issues/{issue['id']}"
        assert gates["engineer_signatures"].state == "sign"
        assert gates["engineer_signatures"].links[0].to == f"/issues/{issue['id']}"
        assert gates["packages_fresh"].state == "wait"
        assert {link.to for link in gates["packages_fresh"].links} == {
            f"/documents/{pkg}" for pkg in PACKAGES
        }

        # Packages with all four documents, built from the current model: the gate holds.
        sources = current_sources(tmp_path / "01_BASE_GEOMETRY")
        for pkg in PACKAGES:
            folder = tmp_path / "03_DELIVERABLES" / pkg
            folder.mkdir(parents=True)
            for name in SLOTS:
                (folder / name).write_bytes(b"x")
            (folder / "package_meta.json").write_text(
                json.dumps({"current_version": "v1.4", "sources": sources}), "utf-8"
            )
        assert object_stage.check_gates(ctx, "project")[1].state == "ok"

        # The house model changes after the release: the package is from the old model.
        (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("house v2", "utf-8")
        packages = next(
            g for g in object_stage.check_gates(ctx, "project") if g.key == "packages_fresh"
        )
        assert packages.state == "wait" and "прежней модели" in packages.detail

        client.patch(f"/api/issues/{issue['id']}", headers=GIP, json={"status": "resolved"})
        gates = {g.key: g for g in object_stage.check_gates(ctx, "project")}
        assert gates["no_open_issues"].state == "ok" and gates["engineer_signatures"].state == "ok"


def test_records_from_before_the_reference_process_still_read(tmp_path: Path) -> None:
    """A stage key recorded before the reference process reads as the stage it is now."""
    from sqlalchemy import insert

    from karkas_ai.db import transaction
    from karkas_ai.db.schema import object_stage_events, tasks

    cfg = _object(tmp_path, FULL_PASSPORT)
    with TestClient(create_app(cfg)) as client:
        with transaction() as conn:
            conn.execute(
                insert(object_stage_events).values(
                    stage="survey",
                    from_stage="idea",
                    by_name="Алишер Юсупов",
                    by_role="gip",
                    note="",
                    gates=[],
                )
            )
            conn.execute(
                insert(tasks).values(
                    title="Обмер дома",
                    brief="",
                    domain="D01_Architecture_Layout",
                    stage="survey",
                    assignee="role:foreman",
                    approver="role:gip",
                    issued_by_name="Алишер Юсупов",
                    issued_by_role="gip",
                    state="work",
                    ball_party="role:foreman",
                    inputs=[],
                    checks=[],
                )
            )
        stage = client.get("/api/object/stage", headers=GIP).json()
        assert stage["current"] == "brief" and stage["current_name"] == "Задание"
        # The history keeps the name the stage had when the move was recorded.
        assert stage["history"][0]["stage_name"] == "Обмер"
        (task,) = client.get("/api/tasks?stage=brief", headers=GIP).json()
        assert task["stage"] == "brief" and task["stage_label"] == "Задание"
        board = client.get("/api/tasks/board", headers=GIP).json()
        assert next(s for s in board["stages"] if s["key"] == "brief")["issued"] == 1
