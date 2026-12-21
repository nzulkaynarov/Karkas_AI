"""Entered for a participant without access (plan package 2.8).

The workshop's material, received in a messenger, lies in the archive under the workshop's
name, marked with who entered it, how and when it came.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
SHOP = "Цех «Мебель-Мастер»"


def _object(tmp_path: Path) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        "# Паспорт\n\n- **Object Name:** Дом у реки\n", "utf-8"
    )
    return Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN}",
        auth_disabled=False,
        object_template=TEMPLATE,
    )


def _add(client: TestClient, **body: object) -> dict:
    view = client.post("/api/team/members", headers=GIP, json={"kind": "person", **body}).json()
    return next(m for m in view["members"] if m["name"] == body["name"])


def _sign_in(client: TestClient, member_id: int, name: str) -> None:
    link = client.post(f"/api/team/members/{member_id}/invite", headers=GIP).json()["link"]
    client.cookies.clear()
    token = link.rsplit("/join/", 1)[1]
    assert client.post("/api/auth/join", json={"token": token, "name": name}).status_code == 200


def test_the_workshop_material_lies_under_its_name_marked_who_entered_it(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        nodira = _add(client, name="Нодира Саидова", works_as="Снабжение", access="section")
        timur = _add(client, name="Тимур Алиев", works_as="Конструктор", access="section")
        shop = _add(
            client,
            kind="company",
            name=SHOP,
            contact_name="Фаррух Валиев",
            works_as="Изготовитель кухни и шкафов",
            sections=["D04_Custom_Fabrication"],
            access="none",
            proxy_id=nodira["id"],
        )
        task = client.post(
            "/api/tasks",
            headers=GIP,
            json={
                "title": "Кухня и шкафы: раскрой и цена",
                "domain": "D04_Custom_Fabrication",
                "stage": "project",
                "assignee": shop["party"],
                "checks": ["result_files"],
            },
        ).json()
        team = client.get("/api/team", headers=GIP).json()
        assert (
            next(m for m in team["members"] if m["id"] == shop["id"])["open_task_id"] == task["id"]
        )

        # Another member may not enter for the workshop.
        _sign_in(client, timur["id"], "Тимур Алиев")
        refused = client.post(
            f"/api/tasks/{task['id']}/proxy",
            data={"kind": "question", "received_via": "phone", "body": "Когда замер?"},
        )
        assert refused.status_code == 403
        assert client.get(f"/api/tasks/{task['id']}").json()["can_enter_for"] is False

        # Its proxy sees the workshop's move as her own and enters for it.
        _sign_in(client, nodira["id"], "Нодира Саидова")
        mine = client.get("/api/tasks?mine=true").json()
        assert [t["id"] for t in mine] == [task["id"]]
        assert client.get(f"/api/tasks/{task['id']}").json()["can_enter_for"] is True
        today = date.today().isoformat()
        got = client.post(
            f"/api/tasks/{task['id']}/proxy",
            data={"kind": "inputs", "received_via": "telegram", "received_on": today},
        )
        assert got.status_code == 200, got.text
        assert got.json()["inputs_confirmed_by"] == SHOP

        question = client.post(
            f"/api/tasks/{task['id']}/proxy",
            data={"kind": "question", "received_via": "phone", "body": "Столешница 2400 или 2600?"},
        )
        event = question.json()["events"][-1]
        assert event["kind"] == "comment" and event["author_name"] == "Нодира Саидова"
        assert event["data"]["proxy"]["for_label"] == SHOP
        assert event["data"]["proxy"]["received"] == "по телефону"

        files = [("files", ("Кухня_раскрой_v2.dxf", b"0\nSECTION\n", "application/dxf"))]
        not_final = client.post(
            f"/api/tasks/{task['id']}/proxy",
            data={"kind": "result", "received_via": "telegram", "received_on": today},
            files=files,
        )
        assert not_final.status_code == 400 and "окончательный" in not_final.json()["detail"]
        entered = client.post(
            f"/api/tasks/{task['id']}/proxy",
            data={
                "kind": "result",
                "received_via": "telegram",
                "received_on": today,
                "final_confirmed": "true",
                "body": "Раскрой от цеха",
            },
            files=files,
        )
        assert entered.status_code == 200, entered.text
        result = entered.json()["results"][-1]
        assert result["made_by"] == SHOP and result["entered_by"] == "Нодира Саидова"
        assert result["how"].startswith("Внёс Нодира Саидова · получено в Telegram, ")

        client.cookies.clear()
        approved = client.post(f"/api/tasks/{task['id']}/approve", headers=GIP, data={"version": 1})
        assert approved.status_code == 200, approved.text
        archive = client.get("/api/tasks/results", headers=GIP).json()
        (item,) = [a for a in archive if a["task_id"] == task["id"]]
        assert item["made_by"] == SHOP and item["entered_by"] == "Нодира Саидова"
        assert "получено в Telegram" in item["how"]


def test_a_leftover_result_folder_is_kept_aside_not_a_failure(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        task = client.post(
            "/api/tasks",
            headers=GIP,
            json={
                "title": "Виды участка",
                "domain": "D05_Visuals_Landscape",
                "stage": "project",
                "assignee": "role:gip",
                "approver": "role:foreman",  # the author never admits their own result
                "checks": ["result_files"],
            },
        ).json()
        stray = tmp_path / "02_WORK_IN_PROGRESS" / "tasks" / str(task["id"]) / "v1"
        stray.mkdir(parents=True)
        (stray / "answer.md").write_text("old", "utf-8")
        handed = client.post(
            f"/api/tasks/{task['id']}/results",
            headers=GIP,
            files=[("files", ("views.pdf", b"%PDF-1.4", "application/pdf"))],
        )
        assert handed.status_code == 200, handed.text
        assert [f.name for f in stray.iterdir()] == ["views.pdf"]
        aside = list((tmp_path / "02_WORK_IN_PROGRESS" / "tasks" / "_orphaned").iterdir())
        assert len(aside) == 1 and (aside[0] / "answer.md").read_text("utf-8") == "old"
