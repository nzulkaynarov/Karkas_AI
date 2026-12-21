"""The project edited in a local stock editor and returned (plan К11)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import model_checkout, pascal_scene

GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
TOKENS = f"gip:Рустам Каримов:{GIP_TOKEN};foreman:Прораб:{FOREMAN_TOKEN}"


def _graph() -> dict[str, Any]:
    nodes = {
        "site_1": {
            "id": "site_1",
            "type": "site",
            "parentId": None,
            "metadata": {},
            "children": ["lvl"],
        },
        "lvl": {
            "id": "lvl",
            "type": "level",
            "parentId": "site_1",
            "children": ["w1", "z1", "sofa"],
        },
        "w1": {
            "id": "w1",
            "type": "wall",
            "parentId": "lvl",
            "start": [0.0, 0.0],
            "end": [4.0, 0.0],
            "thickness": 0.3,
            "height": 3.0,
            "children": ["win"],
        },
        "win": {
            "id": "win",
            "type": "window",
            "parentId": "w1",
            "wallId": "w1",
            "position": [2.0, 1.5, 0.0],
            "width": 1.2,
            "height": 1.4,
        },
        "z1": {
            "id": "z1",
            "type": "zone",
            "name": "Гостиная",
            "parentId": "lvl",
            "polygon": [[0.0, 0.0], [4.0, 0.0], [4.0, 4.0], [0.0, 4.0]],
            "floorFinish": "",
        },
        "sofa": {
            "id": "sofa",
            "type": "item",
            "name": "Диван",
            "parentId": "lvl",
            "position": [1.0, 0.0, 1.0],
        },
    }
    return {"nodes": nodes, "rootNodeIds": ["site_1"]}


def test_compare_sorts_changes_into_what_goes_in_and_what_becomes_an_issue() -> None:
    base = _graph()
    mine = copy.deepcopy(base)
    mine["nodes"]["sofa"]["position"] = [2.0, 0.0, 2.0]
    mine["nodes"]["lamp"] = {
        "id": "lamp",
        "type": "item",
        "name": "Торшер",
        "parentId": "lvl",
        "position": [3, 0, 3],
    }
    mine["nodes"]["lvl"]["children"].append("lamp")
    mine["nodes"]["z1"]["floorFinish"] = "Дуб"
    mine["nodes"]["win"]["width"] = 1.4
    result = model_checkout.compare(base, mine, base)

    assert {c.node_id: c.detail for c in result.furnish} == {
        "lamp": "добавлено",
        "sofa": "передвинуто или изменено",
    }
    assert [(c.node_id, c.fields) for c in result.finish] == [("z1", ["floorFinish"])]
    [shell] = result.shell
    assert shell.label == "Окно в помещении «Гостиная»"
    assert shell.detail == "ширина 1200 → 1400 мм"
    assert not result.conflicts and not result.portal_changed_since
    model_checkout._mark(base, 3)  # the file given out carries its checkout's mark
    assert not model_checkout.compare(base, mine, _graph()).portal_changed_since


def test_merge_keeps_the_portal_sizes_and_asks_about_pieces_changed_on_both_sides() -> None:
    base = _graph()
    mine = copy.deepcopy(base)
    mine["nodes"]["sofa"]["position"] = [2.0, 0.0, 2.0]
    mine["nodes"]["z1"]["floorFinish"] = "Дуб"
    mine["nodes"]["win"]["width"] = 1.4
    portal = copy.deepcopy(base)
    portal["nodes"]["sofa"]["position"] = [3.0, 0.0, 3.0]  # moved in the portal meanwhile
    portal["materials"] = {"oak": {"id": "oak"}}  # the portal's library stays

    comparison = model_checkout.compare(base, mine, portal)
    assert [c.node_id for c in comparison.conflicts] == ["sofa"]

    kept, lost = model_checkout.merge(base, mine, portal, comparison, keep_mine=set())
    assert kept["nodes"]["sofa"]["position"] == [3.0, 0.0, 3.0]
    assert kept["nodes"]["z1"]["floorFinish"] == "Дуб"
    assert kept["nodes"]["win"]["width"] == 1.2  # sizes never change by a return
    assert kept["materials"] == {"oak": {"id": "oak"}} and not lost

    theirs, _ = model_checkout.merge(base, mine, portal, comparison, keep_mine={"sofa"})
    assert theirs["nodes"]["sofa"]["position"] == [2.0, 0.0, 2.0]


def test_merge_adds_a_piece_on_a_new_piece_and_removes_with_children() -> None:
    base = _graph()
    mine = copy.deepcopy(base)
    mine["nodes"]["table"] = {
        "id": "table",
        "type": "item",
        "parentId": "lvl",
        "children": ["vase"],
    }
    mine["nodes"]["vase"] = {"id": "vase", "type": "item", "parentId": "table"}
    mine["nodes"]["lvl"]["children"].append("table")
    del mine["nodes"]["sofa"]
    mine["nodes"]["lvl"]["children"].remove("sofa")
    comparison = model_checkout.compare(base, mine, base)
    merged, lost = model_checkout.merge(base, mine, base, comparison, keep_mine=set())
    assert not lost
    assert "sofa" not in merged["nodes"] and "sofa" not in merged["nodes"]["lvl"]["children"]
    assert merged["nodes"]["table"]["children"] == ["vase"]
    assert "table" in merged["nodes"]["lvl"]["children"]


def test_a_file_from_another_project_or_checkout_is_refused() -> None:
    record = {"id": 7}
    graph = _graph()
    with pytest.raises(model_checkout.CheckoutError, match="не от этой правки"):
        model_checkout.read_returned(json.dumps(graph).encode(), record)
    model_checkout._mark(graph, 8)
    with pytest.raises(model_checkout.CheckoutError, match="не от этой правки"):
        model_checkout.read_returned(json.dumps(graph).encode(), record)
    with pytest.raises(model_checkout.CheckoutError, match="не файл проекта"):
        model_checkout.read_returned(b"not json", record)
    model_checkout._mark(graph, 7)
    assert model_checkout.read_returned(json.dumps(graph).encode(), record)["nodes"]


class FakeStore:
    def __init__(self) -> None:
        self.version = 22
        self.graph = _graph()
        self.saves: list[int] = []

    def fetch(self, upstream: str, project: str) -> dict[str, Any]:
        return {"version": self.version, "graph": copy.deepcopy(self.graph)}

    def save(self, upstream: str, project: str, graph: dict[str, Any], expected: int) -> int:
        if expected != self.version:
            raise pascal_scene.PascalVersionConflict("changed")
        self.graph, self.version = copy.deepcopy(graph), self.version + 1
        self.saves.append(self.version)
        return self.version


def test_take_fetch_compare_return_through_the_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    store = FakeStore()
    monkeypatch.setattr(pascal_scene, "fetch_record", store.fetch)
    monkeypatch.setattr(pascal_scene, "save_scene", store.save)
    monkeypatch.setattr(pascal_scene, "editor_version", lambda upstream: "1.1.6")
    photos: list[str] = []

    def no_export(*args: Any, **kwargs: Any) -> Path:  # the redrawn photo never reaches Pascal
        photos.append("export")
        raise pascal_scene.PascalSceneError("no editor in tests")

    monkeypatch.setattr(pascal_scene, "export_glb", no_export)
    settings = Settings(repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False)
    gip = {"Authorization": f"Bearer {GIP_TOKEN}"}
    foreman = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    with TestClient(create_app(settings)) as client:
        view = client.get("/api/pascal/checkout", headers=gip).json()
        assert view["can_take"] and not view["taken"] and view["project_version"] == 22
        assert client.post("/api/pascal/checkout", headers=foreman).status_code == 403

        taken = client.post("/api/pascal/checkout", headers=gip).json()
        assert taken["mine"] and taken["base_version"] == 22 and taken["editor_version"] == "1.1.6"
        assert taken["import_url"].startswith(
            "http://pascal.localhost:3311/import?src=https%3A%2F%2F"
        )
        assert client.post("/api/pascal/checkout", headers=gip).status_code == 409

        token = taken["import_url"].split("file%2F", 1)[1].split("&", 1)[0]
        served = client.get(f"/api/pascal/checkout/file/{token}")  # the local editor: no sign-in
        assert served.status_code == 200
        assert served.headers["access-control-allow-origin"] == "*"
        assert client.get("/api/pascal/checkout/file/wrong-token").status_code == 404

        mine = served.json()
        mine["nodes"]["sofa"]["position"] = [2.0, 0.0, 2.0]
        mine["nodes"]["win"]["width"] = 1.4
        file = {"file": ("scene_2026-12-21.json", json.dumps(mine).encode())}
        preview = client.post("/api/pascal/checkout/compare", headers=gip, files=file).json()
        assert [c["label"] for c in preview["furnish"]] == ["Предмет «Диван»"]
        assert [c["detail"] for c in preview["shell"]] == ["ширина 1200 → 1400 мм"]
        assert store.saves == []  # comparing writes nothing

        done = client.post("/api/pascal/checkout/return", headers=gip, files=file)
        assert done.status_code == 200, done.text
        result = done.json()
        assert result["version"] == 23 and result["accepted"] == 1 and len(result["issues"]) == 1
        assert result["photos_queued"] == 1  # the living room's draft photo is redrawn
        assert store.graph["nodes"]["sofa"]["position"] == [2.0, 0.0, 2.0]
        assert store.graph["nodes"]["win"]["width"] == 1.2
        assert "karkasCheckout" not in store.graph["nodes"]["site_1"]["metadata"]
        issue = client.get(f"/api/issues/{result['issues'][0]}", headers=gip).json()
        assert issue["title"] == "Окно в помещении «Гостиная»: ширина 1200 → 1400 мм"

        after = client.get("/api/pascal/checkout", headers=gip).json()
        assert not after["taken"] and after["can_take"]
        assert client.get(f"/api/pascal/checkout/file/{token}").status_code == 404


def test_release_without_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    store = FakeStore()
    monkeypatch.setattr(pascal_scene, "fetch_record", store.fetch)
    monkeypatch.setattr(pascal_scene, "editor_version", lambda upstream: "1.1.6")
    settings = Settings(repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False)
    gip = {"Authorization": f"Bearer {GIP_TOKEN}"}
    with TestClient(create_app(settings)) as client:
        client.post("/api/pascal/checkout", headers=gip)
        released = client.delete("/api/pascal/checkout", headers=gip)
        assert released.status_code == 200 and not released.json()["taken"]
        assert client.delete("/api/pascal/checkout", headers=gip).status_code == 409
