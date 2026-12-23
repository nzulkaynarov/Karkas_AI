"""Design and visualisation (plan package 2.9).

The designer hands in a view of every room of the house; calculation checks that none is
missing; the client is shown the views only once every one is approved and the lead engineer
opens the showing. The rooms come from the plan of the house, the finishes from their table.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import base_plan, room_views, team
from karkas_ai.services.auth import Principal

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
GUEST_TOKEN = "guest-token-0123456789abcdef01"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def _plan() -> dict[str, Any]:
    """One room of 10 × 7 m with a 1 × 2 m door in its south wall."""
    return {
        "ceiling": 2700,
        "rooms": [
            {
                "number": 1,
                "name": "Кухня",
                "rect": [400, 400, 10400, 7400],
                "outline": [[400, 400], [10400, 400], [10400, 7400], [400, 7400]],
                "area_m2": 70.0,
            }
        ],
        "walls": [
            {
                "axis": "x",
                "rect": [0, 0, 10800, 400],
                "openings": [
                    {"kind": "door", "rect": [1000, 0, 2000, 400], "width": 1000, "height": 2000}
                ],
            },
            # a wall of another room: its window is not this room's
            {
                "axis": "y",
                "rect": [20000, 0, 20400, 7800],
                "openings": [
                    {
                        "kind": "window",
                        "rect": [20000, 1000, 20400, 2000],
                        "width": 1000,
                        "height": 1500,
                    }
                ],
            },
        ],
    }


def _object(tmp_path: Path, plan: dict[str, Any]) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт\n", "utf-8")
    path = tmp_path / base_plan.PLAN
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan), "utf-8")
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


def test_views_of_every_room_are_shown_to_the_client_only_once_approved(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path, _plan()))) as client:
        task_id = _task(client)
        _designer(client)
        slots = client.get(f"/api/tasks/{task_id}/views").json()
        assert [(s["key"], s["label"]) for s in slots] == [
            ("street-s", "Дом с улицы"),
            ("room-1", "Кухня"),
        ]

        # The kitchen alone: the street view is missing, the move stays with the designer.
        first = client.post(
            f"/api/tasks/{task_id}/views", files={"file:room-1": ("kitchen.png", PNG)}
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
        # the assignment was issued with the retired sizes check: it is checked without it
        assert _checks(second) == {"result_files": True, "room_views": True}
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
        assert client.get("/api/design/views/room-1/image", headers=GUEST).status_code == 400


def test_a_result_handed_in_under_the_editors_keys_is_found_by_the_rooms_name() -> None:
    need = room_views.required(_plan())
    assert need == [("street-s", "Дом с улицы"), ("room-1", "Кухня")]
    earlier = {
        "views": {
            "items": {
                "street-s": {"file": "Вид Дом с улицы.png", "label": "Дом с улицы"},
                "room-zone_0000bd9azdn7xqgs": {"file": "Вид Кухня.png", "label": "Кухня"},
                "room-zone_gone": {"file": "Вид Кладовая.png", "label": "Кладовая"},
            }
        }
    }
    assert room_views._items(earlier, need) == {
        "street-s": {"file": "Вид Дом с улицы.png", "label": "Дом с улицы"},
        "room-1": {"file": "Вид Кухня.png", "label": "Кухня"},
    }
    assert room_views._items(None, need) == {}


def test_finishes_are_counted_from_the_rooms_of_the_plan_and_the_table(tmp_path: Path) -> None:
    plan = _plan()
    plan["rooms"].append(
        {
            "number": 2,
            "name": "Кладовая",
            "rect": [30000, 0, 32000, 2000],
            "outline": [[30000, 0], [32000, 0], [32000, 2000], [30000, 2000]],
            "area_m2": 4.0,
        }
    )
    assert room_views.finishes(tmp_path) == {}
    table = tmp_path / room_views.FINISHES
    table.parent.mkdir(parents=True)
    table.write_text(
        "помещение;пол;стены;потолок\n"
        "Кухня;Керамогранит 600 × 600;Краска, тёплый белый;\n"
        "Кладовая;;;\n",
        "utf-8",
    )
    result = room_views.materials(plan, room_views.finishes(tmp_path))
    rows = {(r.surface, r.finish): r for r in result.rows}
    assert rows[("Пол", "Керамогранит 600 × 600")].area_m2 == 70.0
    # perimeter 34 m × 2.7 m, less the 1 × 2 m door; the other room's window is not counted
    assert rows[("Стены", "Краска, тёплый белый")].area_m2 == round(34 * 2.7 - 2, 1)
    assert rows[("Потолок", "не выбрана")].rooms == ["Кладовая", "Кухня"]
    assert result.rooms_without_finish == ["Кладовая", "Кухня"]
    assert result.rooms == 2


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
