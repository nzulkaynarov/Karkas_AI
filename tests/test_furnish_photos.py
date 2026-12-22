"""Model photos: the scene and camera are stored as a D05 draft and rendered by Blender."""

from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import pascal_scene, photo_render
from tests.test_proposals import FOREMAN_TOKEN, GIP_TOKEN

GUEST_TOKEN = "guest-token-0123456789abcdef01"
TOKENS = f"gip:ГИП:{GIP_TOKEN};foreman:Прораб:{FOREMAN_TOKEN};guest:Заказчик:{GUEST_TOKEN}"
GLB = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 16
CAMERA = {
    "position": [20.66, 1.6, -2.0],
    "quaternion": [0, 0, 0, 1],
    "fov": 60,
    "resolution": {"w": 1920, "h": 1080},
}


def _fake_blender(tmp_path: Path, *, fail: bool = False) -> Path:
    """Stands in for Blender: writes the photo and prints the result line the script prints."""
    path = tmp_path / "fake-blender"
    body = (
        "import sys\nargs = sys.argv[sys.argv.index('--') + 1:]\n"
        + ("sys.stderr.write('GPU lost\\n'); sys.exit(1)\n" if fail else "")
        + "open(args[2], 'wb').write(b'\\x89PNG fake')\n"
        + 'print(\'PHOTO_RESULT {"engine": "BLENDER_EEVEE", "render_seconds": 7.1}\')\n'
    )
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _create(wip: Path, **overrides: object) -> dict:
    kwargs: dict = {
        "scene_glb": GLB,
        "camera": CAMERA,
        "quality": "fast",
        "variant": "main",
        "requested_by": "ГИП",
        "max_scene_bytes": 1024,
    } | overrides
    return photo_render.create_photo(wip, **kwargs)


def test_request_is_stored_then_rendered(tmp_path: Path) -> None:
    wip = tmp_path / "02_WORK_IN_PROGRESS"
    record = _create(wip)
    folder = wip / "D05_Visuals_Landscape" / "furnish_photos" / record["id"]
    assert record["status"] == "queued"
    assert (folder / "scene.glb").read_bytes() == GLB
    assert json.loads((folder / "camera.json").read_text(encoding="utf-8"))["fov"] == 60

    steps: list[str] = []
    done = photo_render.render_photo(
        wip,
        record["id"],
        blender_cmd=_fake_blender(tmp_path),
        script=tmp_path / "unused.py",
        timeout_s=60,
        progress=lambda _pct, msg: steps.append(msg),
    )
    assert done["status"] == "done" and done["render_seconds"] == 7.1
    assert done["engine"] == "BLENDER_EEVEE" and "EEVEE" in steps[0]
    assert photo_render.photo_image(wip, record["id"]).read_bytes().startswith(b"\x89PNG")
    assert [p["id"] for p in photo_render.list_photos(wip)] == [record["id"]]


def test_failed_render_keeps_blender_message(tmp_path: Path) -> None:
    wip = tmp_path / "02_WORK_IN_PROGRESS"
    record = _create(wip, quality="high")
    with pytest.raises(photo_render.PhotoError, match="GPU lost"):
        photo_render.render_photo(
            wip,
            record["id"],
            blender_cmd=_fake_blender(tmp_path, fail=True),
            script=tmp_path / "unused.py",
            timeout_s=60,
        )
    failed = photo_render.get_photo(wip, record["id"])
    assert failed["status"] == "failed" and "GPU lost" in failed["error"]
    with pytest.raises(photo_render.PhotoNotFoundError):
        photo_render.photo_image(wip, record["id"])


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"scene_glb": b"not a glb"}, "GLB"),
        ({"scene_glb": GLB + b"\x00" * 2048}, "больше"),
        ({"quality": "ultra"}, "Качество"),
        ({"camera": {"position": [0, 1]}}, "позиция"),
        ({"camera": CAMERA | {"fov": 200}}, "угол"),
        ({"camera": CAMERA | {"resolution": {"w": 99999, "h": 10}}}, "размер"),
        ({"camera": CAMERA | {"hidden_ids": ["wall 1; rm"]}}, "Скрытые"),
        ({"camera": CAMERA | {"section": {"enabled": True, "axis": "w"}}}, "Сечение"),
    ],
)
def test_bad_requests_are_refused(tmp_path: Path, overrides: dict, message: str) -> None:
    with pytest.raises(photo_render.PhotoError, match=message):
        _create(tmp_path / "02_WORK_IN_PROGRESS", **overrides)
    assert not (tmp_path / "02_WORK_IN_PROGRESS" / "D05_Visuals_Landscape").exists()


def test_photo_ids_are_checked(tmp_path: Path) -> None:
    with pytest.raises(photo_render.PhotoError):
        photo_render.get_photo(tmp_path, "../../etc")


# A master scene as Pascal's scene API returns it: one level, a closed room, the lot.
MASTER = {
    "rootNodeIds": ["site"],
    "nodes": {
        "site": {
            "id": "site",
            "type": "site",
            "polygon": {"type": "polygon", "points": [[0, 0], [30, 0], [30, 20], [0, 20]]},
        },
        "lvl": {"id": "lvl", "type": "level", "height": 3.08},
        "plate": {
            "id": "plate",
            "type": "slab",
            "parentId": "lvl",
            "plateRole": "base",
            "elevation": 0.5,
        },
        **{
            f"w{i}": {"id": f"w{i}", "type": "wall", "parentId": "lvl", "start": a, "end": b}
            for i, (a, b) in enumerate(
                [([10, 5], [20, 5]), ([20, 5], [20, 12]), ([20, 12], [10, 12]), ([10, 12], [10, 5])]
            )
        },
        "z1": {
            "id": "z1",
            "type": "zone",
            "parentId": "lvl",
            "name": "Кухня",
            "polygon": [[10, 5], [20, 5], [20, 12], [10, 12]],
        },
    },
}


@pytest.mark.slow
def test_api_photo_of_the_master_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    settings = Settings(
        repo_root=tmp_path,
        auth_tokens=TOKENS,
        blender_cmd=_fake_blender(tmp_path),
        # The job must not wait for room on the real host: neighbours' load is not under test.
        host_max_load_per_core=10_000,
        host_min_free_mem_mb=0,
        host_min_free_vram_mb=0,
    )
    monkeypatch.setattr(pascal_scene, "fetch_scene", lambda upstream, project: MASTER)
    monkeypatch.setattr(
        pascal_scene, "fetch_record", lambda upstream, project: {"version": 1, "graph": MASTER}
    )
    monkeypatch.setattr(pascal_scene, "export_glb", lambda *a, **k: GLB)
    foreman = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    guest = {"Authorization": f"Bearer {GUEST_TOKEN}"}
    with TestClient(create_app(settings)) as client:
        views = client.get("/api/pascal/views", headers=guest).json()
        assert [v["id"] for v in views][:3] == ["aerial-sw", "aerial-ne", "street-s"]
        assert views[-1] == {"id": "room-z1", "label": "Внутри: Кухня"}

        request = {"view": "room-z1", "quality": "fast"}
        assert client.post("/api/pascal/photos", json=request, headers=guest).status_code == 403
        missing = client.post("/api/pascal/photos", json={"view": "nope"}, headers=foreman)
        assert missing.status_code == 404

        res = client.post("/api/pascal/photos", json=request, headers=foreman)
        assert res.status_code == 202, res.text
        job = res.json()
        deadline = time.monotonic() + 20
        while job["status"] not in {"succeeded", "failed"} and time.monotonic() < deadline:
            time.sleep(0.1)
            job = client.get(f"/api/jobs/{job['id']}", headers=guest).json()
        assert job["status"] == "succeeded", job
        photo = job["result"]
        assert photo["status"] == "done" and photo["requested_by"] == "Прораб"
        assert photo["variant"] == "Внутри: Кухня"
        image = client.get(f"/api/furnish-photos/{photo['id']}/photo.png", headers=guest)
        assert image.status_code == 200 and image.headers["content-type"] == "image/png"
        assert [p["id"] for p in client.get("/api/furnish-photos", headers=guest).json()] == [
            photo["id"]
        ]
        assert client.get("/api/furnish-photos/bad", headers=guest).status_code == 400
    assert not (tmp_path / "01_BASE_GEOMETRY").exists() or not os.listdir(
        tmp_path / "01_BASE_GEOMETRY"
    )


def test_hidden_layers_and_section_go_to_blender(tmp_path: Path) -> None:
    wip = tmp_path / "02_WORK_IN_PROGRESS"
    section = {"enabled": True, "axis": "y", "position": 2.0, "flipped": False}
    record = _create(
        wip, camera=CAMERA | {"hidden_ids": ["wall_0firsjj1umxt1w"], "section": section}
    )
    folder = wip / "D05_Visuals_Landscape" / "furnish_photos" / record["id"]
    stored = json.loads((folder / "camera.json").read_text(encoding="utf-8"))
    assert stored["hidden_ids"] == ["wall_0firsjj1umxt1w"]
    assert stored["section"] == section
    # a section switched off is not sent at all
    off = _create(wip, camera=CAMERA | {"section": section | {"enabled": False}})
    off_folder = wip / "D05_Visuals_Landscape" / "furnish_photos" / off["id"]
    assert json.loads((off_folder / "camera.json").read_text(encoding="utf-8"))["section"] is None
