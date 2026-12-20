"""Furnishing variants: drafts beside the model, saved by the ГИП, stale-model warning."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import furnishing_service
from tests.test_proposals import FOREMAN_TOKEN, GIP_TOKEN, TOKENS

SCENE = {"nodes": {"site_1": {"id": "site_1", "type": "site"}}, "rootNodeIds": ["site_1"]}


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "01_BASE_GEOMETRY").mkdir()
    (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text(
        "ISO-10303-21; v1", encoding="utf-8"
    )
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    return tmp_path


def test_save_list_and_model_change(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    wip, base = repo / "02_WORK_IN_PROGRESS", repo / "01_BASE_GEOMETRY"
    saved = furnishing_service.save_variant(
        wip, base, "main", name="Основной", scene=SCENE, saved_by="ГИП"
    )
    assert saved["model_changed"] is False
    path = wip / "D01_Architecture_Layout" / "furnishing" / "main.json"
    assert path.is_file() and oct(path.stat().st_mode & 0o777) == "0o644"
    assert furnishing_service.get_variant(wip, base, "main")["scene"] == SCENE

    # The house model is rebuilt after the variant was laid out.
    (base / "dream_home.ifc").write_text("ISO-10303-21; v2", encoding="utf-8")
    [summary] = furnishing_service.list_variants(wip, base)
    assert summary["slug"] == "main" and summary["model_changed"] is True


@pytest.mark.parametrize("slug", ["../x", "Main", "", "a" * 41, "a/b"])
def test_slug_is_checked(tmp_path: Path, slug: str) -> None:
    repo = _repo(tmp_path)
    with pytest.raises(furnishing_service.FurnishingError):
        furnishing_service.save_variant(
            repo / "02_WORK_IN_PROGRESS",
            repo / "01_BASE_GEOMETRY",
            slug,
            name="",
            scene=SCENE,
            saved_by="ГИП",
        )


def test_scene_must_look_like_pascal(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    with pytest.raises(furnishing_service.FurnishingError, match="nodes"):
        furnishing_service.save_variant(
            repo / "02_WORK_IN_PROGRESS",
            repo / "01_BASE_GEOMETRY",
            "main",
            name="",
            scene={},
            saved_by="ГИП",
        )


def test_api_gip_saves_foreman_reads(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    client = TestClient(create_app(Settings(repo_root=repo, auth_tokens=TOKENS)))
    gip = {"Authorization": f"Bearer {GIP_TOKEN}"}
    foreman = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    body = {"name": "Основной", "scene": SCENE}

    assert client.put("/api/furnishing/main", json=body, headers=foreman).status_code == 403
    assert client.get("/api/furnishing/main", headers=foreman).status_code == 404

    saved = client.put("/api/furnishing/main", json=body, headers=gip)
    assert saved.status_code == 200 and saved.json()["saved_by"] == "ГИП"
    index = client.get("/api/furnishing", headers=foreman).json()
    assert index["assets_mirror"] is False
    assert [v["slug"] for v in index["variants"]] == ["main"]
    assert client.get("/api/furnishing/main", headers=foreman).json()["scene"] == SCENE
    assert client.put("/api/furnishing/Bad_Slug", json=body, headers=gip).status_code == 400
    # The base model is never written by furnishing.
    assert (repo / "01_BASE_GEOMETRY" / "dream_home.ifc").read_text(
        encoding="utf-8"
    ) == "ISO-10303-21; v1"
