"""Saved views of the furnish page and issues pinned in its 3D scene."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS
from tests.test_proposals import FOREMAN_TOKEN, GIP_TOKEN

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
SETTINGS = {
    "camera": {"position": [20.0, 1.6, -2.0], "target": [21.0, 1.5, -6.0], "fov": 50},
    "hidden_layers": ["site", "furniture"],
    "wall_mode": "cutaway",
    "section": {"enabled": True, "axis": "y", "position": 2.0},
    "view_mode": "3d",
}
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}


def _client(tmp_path: Path) -> TestClient:
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir(exist_ok=True)
    return TestClient(create_app(Settings(repo_root=tmp_path, auth_tokens=TOKENS)))


def test_views_are_saved_shared_and_removed_by_author_or_gip(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        form = {"name": "  Ванная   для сантехника ", "settings": json.dumps(SETTINGS)}
        png = {"thumbnail": ("view.png", PNG, "image/png")}
        assert (
            client.post("/api/furnish-views", data=form, files=png, headers=GUEST).status_code
            == 403
        )

        res = client.post("/api/furnish-views", data=form, files=png, headers=FOREMAN)
        assert res.status_code == 201, res.text
        view = res.json()
        assert view["name"] == "Ванная для сантехника"
        assert view["created_by"] == "Прораб" and view["has_thumbnail"]
        assert view["settings"]["hidden_layers"] == ["site", "furniture"]
        assert view["settings"]["section"]["enabled"] is True

        # Everyone opens the team's views.
        listed = client.get("/api/furnish-views", headers=GUEST).json()
        assert [v["id"] for v in listed] == [view["id"]]
        thumb = client.get(f"/api/furnish-views/{view['id']}/thumbnail.png", headers=GUEST)
        assert thumb.status_code == 200 and thumb.content == PNG

        # The guest may not delete; the ГИП may delete anyone's view.
        assert client.delete(f"/api/furnish-views/{view['id']}", headers=GUEST).status_code == 403
        assert client.delete(f"/api/furnish-views/{view['id']}", headers=GIP).status_code == 204
        assert client.get("/api/furnish-views", headers=GUEST).json() == []


def test_bad_views_are_refused(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        bad_layer = SETTINGS | {"hidden_layers": ["rocket"]}
        for form in (
            {"name": " ", "settings": json.dumps(SETTINGS)},
            {"name": "Вид", "settings": json.dumps(bad_layer)},
            {"name": "Вид", "settings": "{"},
        ):
            assert client.post("/api/furnish-views", data=form, headers=GIP).status_code == 400
        not_png = {"thumbnail": ("v.png", b"GIF89a", "image/png")}
        form = {"name": "Вид", "settings": json.dumps(SETTINGS)}
        res = client.post("/api/furnish-views", data=form, files=not_png, headers=GIP)
        assert res.status_code == 400
        assert client.get("/api/furnish-views/../x/thumbnail.png", headers=GIP).status_code in {
            400,
            404,
        }


def test_foreman_cannot_delete_someone_elses_view(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        form = {"name": "Кухня", "settings": json.dumps(SETTINGS)}
        view = client.post("/api/furnish-views", data=form, headers=GIP).json()
        assert view["has_thumbnail"] is False
        assert client.delete(f"/api/furnish-views/{view['id']}", headers=FOREMAN).status_code == 403


def test_issue_keeps_its_3d_pin_and_view(tmp_path: Path) -> None:
    scene = {
        "point": [20.5, 1.2, -5.0],
        "camera": {"position": [20.0, 1.6, -2.0], "target": [20.5, 1.2, -5.0], "fov": 50},
        "targets": [{"id": "wall_abc", "type": "imported-mesh", "name": "Стена кухни"}],
        "variant": "main",
    }
    with _client(tmp_path) as client:
        res = client.post(
            "/api/issues",
            data={"title": "Розетка за холодильником", "location": json.dumps({"scene": scene})},
            files=[("files", ("view.png", PNG, "image/png"))],
            headers=FOREMAN,
        )
        assert res.status_code == 200, res.text
        issue = res.json()
        assert issue["location"]["scene"]["point"] == [20.5, 1.2, -5.0]
        assert issue["location"]["scene"]["targets"][0]["name"] == "Стена кухни"
        assert issue["attachment_count"] == 1
        listed = client.get("/api/issues", headers=GIP).json()
        assert listed[0]["location"]["scene"]["camera"]["fov"] == 50
        # A malformed pin is refused, not stored half-way.
        broken = {"scene": {"point": [1, 2], "camera": scene["camera"]}}
        res = client.post(
            "/api/issues",
            data={"title": "x", "location": json.dumps(broken)},
            headers=FOREMAN,
        )
        assert res.status_code in {400, 422}
