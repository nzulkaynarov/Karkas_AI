"""Design and visualisation (plan package 2.9).

The designer hands in a view of every room of the model; calculation checks that none is
missing and that the house's sizes were not changed in the editor; the client is shown the
views only once every one is approved and the lead engineer opens the showing.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import pascal_house, pascal_scene, room_views, team
from karkas_ai.services.auth import Principal
from tests.test_furnish_photos import MASTER

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
GUEST_TOKEN = "guest-token-0123456789abcdef01"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def _scene() -> dict[str, Any]:
    scene = copy.deepcopy(MASTER)
    scene["nodes"]["z1"].update(
        floorFinish="Керамогранит 600 × 600", wallFinish="Краска, тёплый белый", ceilingHeight=2.7
    )
    scene["nodes"]["z1"]["boundaryWallIds"] = ["w0"]
    scene["nodes"]["w0"]["children"] = ["d1"]
    scene["nodes"]["d1"] = {"id": "d1", "type": "door", "width": 1.0, "height": 2.0}
    return scene


def _object(tmp_path: Path, scene: dict[str, Any]) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт\n", "utf-8")
    record = tmp_path / pascal_house.RECORD
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"shell": pascal_house.shell_fingerprint(scene)}), "utf-8")
    return Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN};guest:Заказчик:{GUEST_TOKEN}",
        auth_disabled=False,
        object_template=TEMPLATE,
    )


def _designer(client: TestClient) -> None:
    view = client.post(
        "/api/team/members",
        headers=GIP,
        json={
            "kind": "person",
            "name": "Камила Ахмедова",
            "works_as": "Дизайнер интерьера",
            "sections": ["design"],
            "access": "section",
        },
    ).json()
    member = next(m for m in view["members"] if m["name"] == "Камила Ахмедова")
    link = client.post(f"/api/team/members/{member['id']}/invite", headers=GIP).json()["link"]
    token = link.rsplit("/join/", 1)[1]
    assert client.post(
        "/api/auth/join", json={"token": token, "name": "Камила Ахмедова"}
    ).is_success


def _task(client: TestClient) -> int:
    return client.post(
        "/api/tasks",
        headers=GIP,
        json={
            "title": "Дизайн и визуализация",
            "domain": "design",
            "stage": "project",
            "assignee": "domain:design",
            "checks": ["result_files", "room_views", "model_sizes"],
        },
    ).json()["id"]


def _checks(detail: dict[str, Any]) -> dict[str, bool]:
    return {c["key"]: c["ok"] for c in detail["results"][0]["checks"]}


def test_views_of_every_room_are_shown_to_the_client_only_once_approved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = _scene()
    monkeypatch.setattr(pascal_scene, "fetch_scene", lambda upstream, project: scene)
    with TestClient(create_app(_object(tmp_path, scene))) as client:
        task_id = _task(client)
        _designer(client)
        slots = client.get(f"/api/tasks/{task_id}/views").json()
        assert [(s["key"], s["label"]) for s in slots] == [
            ("street-s", "Дом с улицы"),
            ("room-z1", "Кухня"),
        ]

        # The kitchen alone: the street view is missing, the move stays with the designer.
        first = client.post(
            f"/api/tasks/{task_id}/views", files={"file:room-z1": ("kitchen.png", PNG)}
        )
        assert first.status_code == 200, first.text
        assert first.json()["state"] == "check_failed"
        assert _checks(first.json())["room_views"] is False
        assert "Дом с улицы" in first.json()["results"][0]["checks"][1]["detail"]

        # The street view next: the kitchen comes from the previous version.
        second = client.post(
            f"/api/tasks/{task_id}/views", files={"file:street-s": ("street.jpg", b"jpeg")}
        ).json()
        assert second["state"] == "approval", second["results"][0]["checks"]
        assert _checks(second) == {"result_files": True, "room_views": True, "model_sizes": True}
        assert sorted(f["name"] for f in second["results"][0]["files"]) == [
            "Вид Дом с улицы.jpg",
            "Вид Кухня.png",
        ]
        assert (
            client.post(
                f"/api/tasks/{task_id}/views", files={"file:room-zz": ("x.png", PNG)}
            ).status_code
            == 400
        )

        # Nothing for the client yet, and the showing stays closed until all are approved.
        client.cookies.clear()
        assert client.get("/api/design/views", headers=GUEST).json()["items"] == []
        assert client.get("/api/design/materials", headers=GUEST).status_code == 403
        team_view = client.get("/api/design/views", headers=GIP).json()
        assert [i["state"] for i in team_view["items"]] == ["review", "review"]
        assert team_view["can_show"] is False
        assert client.post("/api/design/show", headers=GIP).status_code == 400

        approved = client.post(
            f"/api/tasks/{task_id}/approve", headers=GIP, data={"version": "2"}
        ).json()
        assert approved["state"] == "approved"
        assert client.get("/api/design/views", headers=GUEST).json()["items"] == []
        assert client.post("/api/design/show", headers=GUEST).status_code == 403

        shown = client.post("/api/design/show", headers=GIP).json()
        assert shown["shown"] is True and shown["shown_by"] == "Алишер Юсупов"
        client_view = client.get("/api/design/views", headers=GUEST).json()
        assert [i["label"] for i in client_view["items"]] == ["Дом с улицы", "Кухня"]
        assert client_view["task_id"] is None
        kitchen = client.get(client_view["items"][1]["image_url"], headers=GUEST)
        assert kitchen.status_code == 200 and kitchen.content == PNG

        # Closing the showing hides it again.
        client.post("/api/design/show/close", headers=GIP)
        assert client.get("/api/design/views", headers=GUEST).json()["items"] == []
        assert client.get("/api/design/views/room-z1/image", headers=GUEST).status_code == 400


def test_a_wall_moved_in_the_editor_does_not_pass_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = _scene()
    monkeypatch.setattr(pascal_scene, "fetch_scene", lambda upstream, project: scene)
    with TestClient(create_app(_object(tmp_path, scene))) as client:
        task_id = _task(client)
        _designer(client)
        # Furniture and finishes may change; that is not a change of sizes.
        scene["nodes"]["chair"] = {"id": "chair", "type": "item", "position": [12, 0, 6]}
        scene["nodes"]["z1"]["floorFinish"] = "Паркетная доска, дуб"
        views = {
            "file:room-z1": ("kitchen.png", PNG),
            "file:street-s": ("street.png", PNG),
        }
        assert client.post(f"/api/tasks/{task_id}/views", files=views).json()["state"] == (
            "approval"
        )

        scene["nodes"]["w1"]["end"] = [20, 12.3]
        again = client.post(f"/api/tasks/{task_id}/views", files=views).json()
        assert again["state"] == "check_failed"
        sizes = next(c for c in again["results"][0]["checks"] if c["key"] == "model_sizes")
        assert sizes["ok"] is False and "замечание" in sizes["detail"]


def test_finishes_are_counted_from_the_rooms_of_the_model() -> None:
    scene = _scene()
    scene["nodes"]["z2"] = {
        "id": "z2",
        "type": "zone",
        "parentId": "lvl",
        "name": "Кладовая",
        "polygon": [[0, 0], [2, 0], [2, 2], [0, 2]],
    }
    result = room_views.materials(scene)
    rows = {(r.surface, r.finish): r for r in result.rows}
    assert rows[("Пол", "Керамогранит 600 × 600")].area_m2 == 70.0
    # perimeter 34 m × 2.7 m, less the 1 × 2 m door
    assert rows[("Стены", "Краска, тёплый белый")].area_m2 == round(34 * 2.7 - 2, 1)
    assert rows[("Потолок", "не выбрана")].rooms == ["Кладовая", "Кухня"]
    assert result.rooms_without_finish == ["Кладовая", "Кухня"]


def test_the_design_lead_works_in_the_editor_an_executor_only_views() -> None:
    sections = frozenset({"design"})
    lead = Principal(name="Камила", role="foreman", acts_for=("domain:design",), access="section")
    executor = Principal(
        name="Сардор", role="foreman", acts_for=("domain:design",), access="executor"
    )
    other = Principal(name="Тимур", role="foreman", acts_for=("domain:D04",), access="section")
    assert team.may_edit_model(lead, sections)
    assert not team.may_edit_model(executor, sections)
    assert not team.may_edit_model(other, sections)
    assert team.may_edit_model(Principal(name="ГИП", role="gip"), sections)
