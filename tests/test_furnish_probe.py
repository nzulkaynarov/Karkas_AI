"""The trial scene (EH built by Pascal's own commands) is a view-only draft behind login."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS


def test_probe_scene_is_served_to_signed_in_people_only(tmp_path: Path) -> None:
    probe_dir = (
        tmp_path / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "furnishing" / "probe"
    )
    probe_dir.mkdir(parents=True)
    settings = Settings(repo_root=tmp_path, auth_tokens=TOKENS)
    guest = {"Authorization": f"Bearer {GUEST_TOKEN}"}
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/furnish-probe", headers=guest).status_code == 404  # not built yet
        scene = {"kind": "furnish_probe", "scene": {"nodes": {}, "rootNodeIds": []}}
        (probe_dir / "scene.json").write_text(json.dumps(scene), encoding="utf-8")
        assert client.get("/api/furnish-probe").status_code == 401
        res = client.get("/api/furnish-probe", headers=guest)
        assert res.status_code == 200
        assert res.json()["kind"] == "furnish_probe"
