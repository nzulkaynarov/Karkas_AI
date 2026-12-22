"""The master model as a file for Blender: built on request, honest about its version."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import pascal_scene
from karkas_ai.services.auth import required_role
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS
from tests.test_proposals import FOREMAN_TOKEN

FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}


def _wait(client: TestClient, not_state: str = "building") -> dict[str, Any]:
    for _ in range(200):
        view: dict[str, Any] = client.get("/api/pascal/export", headers=FOREMAN).json()
        if view["state"] != not_state:
            return view
        time.sleep(0.02)
    raise AssertionError("the file was not built")


def test_the_file_is_built_once_and_says_which_version_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    version = [22]
    go = threading.Event()
    exports: list[int] = []

    def export(*args: Any, **kwargs: Any) -> bytes:
        exports.append(version[0])
        go.wait(10)
        if version[0] == 24:
            raise pascal_scene.PascalSceneError("редактор не ответил вовремя, сервер занят.")
        return b"glTF model"

    monkeypatch.setattr(
        pascal_scene, "fetch_record", lambda *a: {"version": version[0], "graph": {"nodes": {}}}
    )
    monkeypatch.setattr(pascal_scene, "export_glb", export)
    settings = Settings(
        repo_root=tmp_path,
        auth_tokens=TOKENS,
        host_max_load_per_core=10_000,
        host_min_free_mem_mb=0,
        host_min_free_vram_mb=0,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/pascal/export", headers=GUEST).status_code == 403
        assert client.get("/api/pascal/export/model.glb", headers=GUEST).status_code == 403
        assert client.get("/api/pascal/export", headers=FOREMAN).json()["state"] == "none"
        assert client.get("/api/pascal/export/model.glb", headers=FOREMAN).status_code == 404

        first = client.post("/api/pascal/export", headers=FOREMAN).json()
        assert first["state"] == "building" and first["version"] == 22
        assert client.post("/api/pascal/export", headers=FOREMAN).json()["state"] == "building"
        go.set()
        ready = _wait(client)
        assert ready["state"] == "ready" and ready["version"] == 22 and ready["size_bytes"] == 10
        assert exports == [22]  # the second press joined the first
        got = client.get("/api/pascal/export/model.glb", headers=FOREMAN)
        assert got.content == b"glTF model" and "_v22.glb" in got.headers["content-disposition"]

        version[0] = 23
        old = client.get("/api/pascal/export", headers=FOREMAN).json()
        assert old["state"] == "outdated"
        assert (old["version"], old["project_version"]) == (22, 23)

        version[0] = 24
        client.post("/api/pascal/export", headers=FOREMAN)
        failed = _wait(client)
        assert failed["state"] == "failed" and failed["error"] == "сервер занят"


def test_who_may_build_the_file() -> None:
    assert required_role("POST", "/api/pascal/export") == "foreman"
    assert required_role("GET", "/api/pascal/export/model.glb") == "foreman"
