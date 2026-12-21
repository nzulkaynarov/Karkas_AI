"""Own 3D models: uploaded by the ГИП, prepared by Blender, put into the Pascal project."""

from __future__ import annotations

import stat
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.routes import model_views as model_views_routes
from karkas_ai.services import furnish_takeoff, pascal_models, pascal_scene
from tests.test_furnish_photos import GUEST_TOKEN, MASTER, TOKENS
from tests.test_pascal_context import _glb
from tests.test_proposals import FOREMAN_TOKEN, GIP_TOKEN

REPO = Path(__file__).resolve().parents[1]
TRIANGLE = _glb([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0], [0, 1, 2], [0.0, 0.0, 0.0, 1.0])


def _fake_blender(tmp_path: Path, *, fail: bool = False) -> Path:
    """Stands in for Blender: writes the prepared GLB and prints the result line."""
    path = tmp_path / "fake-blender"
    out = tmp_path / "triangle.glb"
    out.write_bytes(TRIANGLE)
    body = "import shutil, sys\nargs = sys.argv[sys.argv.index('--') + 1:]\n" + (
        'print(\'MODEL_RESULT {"error": "в файле нет сеток"}\'); sys.exit(1)\n'
        if fail
        else f"shutil.copy({str(out)!r}, args[1])\n"
        'print(\'MODEL_RESULT {"triangles_in": 90000, "triangles": 20000, '
        '"size_m": [0.8, 0.75, 1.6]}\')\n'
    )
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class FakePascal:
    """Stands in for the Pascal MCP service: records the patches, numbers new nodes."""

    def __init__(self) -> None:
        self.patches: list[dict[str, Any]] = []

    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        if name == "load_scene":
            return {"id": arguments["id"]}
        assert name == "apply_patch"
        self.patches.extend(arguments["patches"])
        created = [f"imesh_{i}" for i, p in enumerate(arguments["patches"]) if p["op"] == "create"]
        return {"createdIds": created}

    def __enter__(self) -> FakePascal:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _create(wip: Path, **overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "data": TRIANGLE,
        "filename": "Кресло.glb",
        "name": "  Кресло  у окна ",
        "units": "m",
        "place": "z1",
        "uploaded_by": "ГИП",
        "max_bytes": 1024 * 1024,
    } | overrides
    return pascal_models.create_model(wip, **kwargs)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"filename": "chair.skp"}, "Формат"),
        ({"units": "ft"}, "Единицы"),
        ({"data": b""}, "пустой"),
        ({"data": b"x" * 2048, "filename": "a.obj"}, "больше"),
        ({"data": b"not a glb"}, "GLB"),
    ],
)
def test_bad_uploads_are_refused(tmp_path: Path, overrides: dict, message: str) -> None:
    with pytest.raises(pascal_models.ModelError, match=message):
        _create(tmp_path, max_bytes=1024, **overrides)


def test_model_is_prepared_then_placed_in_the_room_and_removed(tmp_path: Path) -> None:
    record = _create(tmp_path)
    assert record["name"] == "Кресло у окна" and record["status"] == "queued"
    prepared = pascal_models.prepare_model(
        tmp_path,
        record["id"],
        blender_cmd=_fake_blender(tmp_path),
        script=REPO / "scripts" / "prepare_pascal_model.py",
        max_triangles=20000,
        timeout_s=30,
    )
    assert prepared["status"] == "prepared" and prepared["size_m"] == [0.8, 0.75, 1.6]

    pascal = FakePascal()
    placed = pascal_models.place_model(
        tmp_path, record["id"], project="yangibazar", graph=MASTER, pascal=pascal
    )
    assert placed["status"] == "placed" and placed["placed_in"] == "Кухня"
    [patch] = pascal.patches
    node = patch["node"]
    assert patch["parentId"] == "lvl" and node["type"] == "imported-mesh"
    # the room's centre, on its raised floor
    assert node["position"] == [15.0, 0.5, 8.5]
    assert node["metadata"]["karkasModel"] == record["id"]
    assert node["metadata"]["ifcType"] == "IFCFURNISHINGELEMENT"
    assert node["primitives"][0]["indices"] == [0, 1, 2]

    graph = {"nodes": {"imesh_0": {"id": "imesh_0", **node}} | MASTER["nodes"]}
    assert pascal_models.in_scene(graph) == {record["id"]}
    pascal_models.remove_model(
        tmp_path, record["id"], project="yangibazar", graph=graph, pascal=pascal
    )
    assert pascal.patches[-1] == {"op": "delete", "id": "imesh_0"}
    assert pascal_models.list_models(tmp_path) == []


def test_outside_goes_south_of_the_house_on_the_ground() -> None:
    level, position, where = pascal_models.placement(MASTER, pascal_models.OUTSIDE)
    assert level == "lvl" and position == [15.0, 0.0, 15.0] and where.startswith("участок")
    with pytest.raises(pascal_models.ModelError, match="помещения"):
        pascal_models.placement(MASTER, "nope")


def test_failed_preparation_keeps_blender_message(tmp_path: Path) -> None:
    record = _create(tmp_path)
    with pytest.raises(pascal_models.ModelError, match="нет сеток"):
        pascal_models.prepare_model(
            tmp_path,
            record["id"],
            blender_cmd=_fake_blender(tmp_path, fail=True),
            script=REPO / "scripts" / "prepare_pascal_model.py",
            max_triangles=20000,
            timeout_s=30,
        )
    assert pascal_models.get_model(tmp_path, record["id"])["status"] == "failed"


def test_takeoff_counts_own_models() -> None:
    node = {"type": "imported-mesh", "name": "Кресло", "metadata": {"kind": "karkas-own-model"}}
    rows = furnish_takeoff.compute_takeoff(REPO, {"nodes": {"a": node, "b": node}})["rows"]
    assert {(r["name"], r["spec"], r["quantity"]) for r in rows} == {("Кресло", "своя модель", 2)}


@pytest.mark.slow
def test_api_gip_uploads_others_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    pascal = FakePascal()
    scene: dict[str, Any] = {"nodes": dict(MASTER["nodes"])}
    monkeypatch.setattr(pascal_scene, "fetch_scene", lambda upstream, project: scene)
    monkeypatch.setattr(model_views_routes, "PascalMcp", lambda: pascal)
    settings = Settings(
        repo_root=tmp_path,
        auth_tokens=TOKENS,
        blender_cmd=_fake_blender(tmp_path),
        # The job must not wait for room on the real host: neighbours' load is not under test.
        host_max_load_per_core=10_000,
        host_min_free_mem_mb=0,
        host_min_free_vram_mb=0,
    )
    gip = {"Authorization": f"Bearer {GIP_TOKEN}"}
    foreman = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    guest = {"Authorization": f"Bearer {GUEST_TOKEN}"}
    upload = {"files": {"file": ("chair.glb", TRIANGLE)}, "data": {"place": "z1", "name": "Кресло"}}
    with TestClient(create_app(settings)) as client:
        places = client.get("/api/pascal/places", headers=guest).json()
        assert places == [
            {"id": "z1", "label": "Кухня"},
            {"id": "outside", "label": "Участок, у южной стены дома"},
        ]
        assert client.post("/api/pascal/models", headers=foreman, **upload).status_code == 403
        bad = client.post(
            "/api/pascal/models", headers=gip, files=upload["files"], data={"place": "nope"}
        )
        assert bad.status_code == 400

        res = client.post("/api/pascal/models", headers=gip, **upload)
        assert res.status_code == 202, res.text
        model = res.json()
        assert model["job_id"] and model["uploaded_by"] == "ГИП"
        deadline = time.monotonic() + 20
        job = client.get(f"/api/jobs/{model['job_id']}", headers=gip).json()
        while job["status"] not in {"succeeded", "failed"} and time.monotonic() < deadline:
            time.sleep(0.1)
            job = client.get(f"/api/jobs/{model['job_id']}", headers=gip).json()
        assert job["status"] == "succeeded", job

        node = {"id": "imesh_0", **pascal.patches[0]["node"]}
        scene["nodes"]["imesh_0"] = node
        [listed] = client.get("/api/pascal/models", headers=guest).json()
        assert listed["status"] == "placed" and listed["in_scene"] is True
        glb = client.get(f"/api/pascal/models/{model['id']}/model.glb", headers=guest)
        assert glb.status_code == 200 and glb.content.startswith(b"glTF")
        assert 'filename="chair.glb"' in glb.headers["content-disposition"]

        assert (
            client.delete(f"/api/pascal/models/{model['id']}", headers=foreman).status_code == 403
        )
        assert client.delete(f"/api/pascal/models/{model['id']}", headers=gip).status_code == 204
        assert pascal.patches[-1] == {"op": "delete", "id": "imesh_0"}
        assert client.get("/api/pascal/models", headers=guest).json() == []
