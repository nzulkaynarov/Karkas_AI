"""Tests for token auth / role policy and the transactional rebuild wrapper."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services.auth import (
    SESSION_COOKIE,
    AuthConfigError,
    parse_tokens,
    required_role,
)
from karkas_ai.services.rebuild_tx import RebuildRolledBackError, run_rebuild_transaction

GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GUEST_TOKEN = "guest-token-0123456789abcdef01"
TOKENS = (
    f"gip:Нурбек (ГИП):{GIP_TOKEN};"
    f"foreman:Прораб Алишер:{FOREMAN_TOKEN};"
    f"guest:Заказчик:{GUEST_TOKEN}"
)


def _client(tmp_path: Path) -> TestClient:
    for rel in ("00_MASTER_CONTEXT", "02_WORK_IN_PROGRESS", "03_DELIVERABLES", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    cfg = Settings(repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False)
    return TestClient(create_app(cfg))


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_parse_tokens_valid_and_invalid() -> None:
    parsed = parse_tokens(TOKENS)
    assert parsed[GIP_TOKEN].role == "gip"
    assert parsed[GIP_TOKEN].name == "Нурбек (ГИП)"
    assert parsed[FOREMAN_TOKEN].has_role("guest")
    assert not parsed[FOREMAN_TOKEN].has_role("gip")
    with pytest.raises(AuthConfigError):
        parse_tokens("admin:Root:" + "x" * 30)
    with pytest.raises(AuthConfigError):
        parse_tokens("gip:Short:abc")
    with pytest.raises(AuthConfigError):
        parse_tokens("no-separators")


def test_required_role_policy_table() -> None:
    assert required_role("GET", "/api/health") is None
    assert required_role("GET", "/api/status/PKG_01_Electrical/v1.2") is None
    assert required_role("GET", "/status/PKG_01_Electrical/v1.2") is None
    assert required_role("GET", "/assets/index.js") is None
    assert required_role("GET", "/api/packages") == "guest"
    assert required_role("HEAD", "/api/packages/PKG_01_Electrical/files/x.pdf") == "guest"
    assert required_role("POST", "/api/rfcs") == "foreman"
    assert required_role("POST", "/api/lidar/upload") == "foreman"
    assert required_role("POST", "/api/packages/PKG_01_Electrical/approve") == "gip"
    assert required_role("POST", "/api/lidar/scans/abc/apply") == "gip"
    assert required_role("POST", "/api/jobs/rebuild") == "gip"
    # Default-deny for unknown write routes.
    assert required_role("DELETE", "/api/anything/new") == "gip"


def test_api_enforces_roles_and_cookie_session(tmp_path: Path) -> None:
    client = _client(tmp_path)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["repo_root"] == ""  # host paths hidden from anonymous callers

    assert client.get("/api/rfcs").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.get("/api/rfcs", headers=_bearer("wrong-token-0123456789abcdef")).status_code == 401
    )

    assert client.get("/api/rfcs", headers=_bearer(GUEST_TOKEN)).status_code == 200
    guest_write = client.post(
        "/api/webhooks/field-voice-rfc",
        json={"transcript": "Проверка"},
        headers=_bearer(GUEST_TOKEN),
    )
    assert guest_write.status_code == 403

    foreman_rfc = client.post(
        "/api/webhooks/field-voice-rfc",
        json={"transcript": "Трещина над проёмом О8"},
        headers=_bearer(FOREMAN_TOKEN),
    )
    assert foreman_rfc.status_code == 200

    foreman_approve = client.post(
        "/api/packages/PKG_01_Electrical/approve",
        json={"version": "v1.0", "confirmed": True},
        headers=_bearer(FOREMAN_TOKEN),
    )
    assert foreman_approve.status_code == 403

    gip_rebuild = client.post(
        "/api/jobs/rebuild", json={"target": "all_eh"}, headers=_bearer(GIP_TOKEN)
    )
    assert gip_rebuild.status_code == 428  # Base Geometry Lock needs explicit confirmation

    assert client.post("/api/auth/login", json={"token": "bad"}).status_code == 401
    login = client.post("/api/auth/login", json={"token": GIP_TOKEN})
    assert login.status_code == 200
    assert login.json()["role"] == "gip"
    assert SESSION_COOKIE in login.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["name"] == "Нурбек (ГИП)"

    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/auth/me").status_code == 401


def _seed_tx_repo(root: Path) -> None:
    (root / "01_BASE_GEOMETRY").mkdir(parents=True)
    (root / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("IFC-OLD", encoding="utf-8")
    pkg = root / "03_DELIVERABLES" / "PKG_01_Electrical"
    pkg.mkdir(parents=True)
    (pkg / "02_Drawings_v1.1.pdf").write_text("PDF-v1.1", encoding="utf-8")
    (pkg / "package_meta.json").write_text('{"draft_version": "v1.1"}', encoding="utf-8")
    scans = root / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "lidar_scans"
    scans.mkdir(parents=True)
    (root / "99_ARCHIVE" / "PKG_01_Electrical" / "20261219T000000Z").mkdir(parents=True)


def test_rebuild_transaction_rolls_back_on_failure(tmp_path: Path) -> None:
    _seed_tx_repo(tmp_path)
    pkg = tmp_path / "03_DELIVERABLES" / "PKG_01_Electrical"
    scans = tmp_path / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "lidar_scans"
    records = ("tasks", "signatures", "stage_packages", "base_returns", "section_returns")

    def failing_rebuild() -> None:
        (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("IFC-NEW", encoding="utf-8")
        (pkg / "02_Drawings_v1.1.pdf").unlink()
        (pkg / "02_Drawings_v1.2.pdf").write_text("PDF-v1.2", encoding="utf-8")
        (pkg / "package_meta.json").write_text('{"draft_version": "v1.2"}', encoding="utf-8")
        (tmp_path / "99_ARCHIVE" / "PKG_01_Electrical" / "20261220T000000Z").mkdir()
        # Concurrent user upload during the rebuild must survive the rollback.
        (scans / "lidar-new.json").write_text("{}", encoding="utf-8")
        for name in records:
            (tmp_path / "02_WORK_IN_PROGRESS" / name / "7").mkdir(parents=True)
            (tmp_path / "02_WORK_IN_PROGRESS" / name / "7" / "file").write_text("x", "utf-8")
        raise RuntimeError("blender crashed")

    with pytest.raises(RebuildRolledBackError, match="blender crashed"):
        run_rebuild_transaction(tmp_path, failing_rebuild)

    for name in records:
        assert (tmp_path / "02_WORK_IN_PROGRESS" / name / "7" / "file").is_file(), name
    assert (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").read_text() == "IFC-OLD"
    assert (pkg / "02_Drawings_v1.1.pdf").read_text() == "PDF-v1.1"
    assert not (pkg / "02_Drawings_v1.2.pdf").exists()
    assert "v1.1" in (pkg / "package_meta.json").read_text()
    assert not (tmp_path / "99_ARCHIVE" / "PKG_01_Electrical" / "20261220T000000Z").exists()
    assert (tmp_path / "99_ARCHIVE" / "PKG_01_Electrical" / "20261219T000000Z").is_dir()
    assert (scans / "lidar-new.json").is_file()


def test_rebuild_transaction_keeps_changes_on_success(tmp_path: Path) -> None:
    _seed_tx_repo(tmp_path)

    def ok_rebuild() -> str:
        (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("IFC-NEW", encoding="utf-8")
        return "done"

    assert run_rebuild_transaction(tmp_path, ok_rebuild) == "done"
    assert (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").read_text() == "IFC-NEW"


def test_the_client_does_not_get_the_working_model(tmp_path: Path) -> None:
    """The client is shown a release; the model of today and its views are the team's."""
    client = _client(tmp_path)
    base = tmp_path / "01_BASE_GEOMETRY"
    (base / "views").mkdir(parents=True)
    names = ("preview.glb", "preview_eh.glb", "yangibazar.ifc", "views/iso.png")
    for name in names:
        (base / name).write_bytes(b"x")

    for name in names:
        url = f"/api/geometry/files/{name}"
        assert client.get(url, headers=_bearer(GUEST_TOKEN)).status_code == 403, name
        assert client.head(url, headers=_bearer(GUEST_TOKEN)).status_code in (403, 405), name
        assert client.get(url, headers=_bearer(FOREMAN_TOKEN)).status_code == 200, name
    around = "/api/geometry/files/x%0A/../preview.glb"
    assert client.get(around, headers=_bearer(GUEST_TOKEN)).status_code in (403, 404)

    seen = client.get("/api/geometry", headers=_bearer(GUEST_TOKEN)).json()
    assert (seen["views_urls"], seen["preview_glb_url"], seen["preview_eh_glb_url"]) == (
        {},
        None,
        None,
    )
    team = client.get("/api/geometry", headers=_bearer(FOREMAN_TOKEN)).json()
    assert team["views_urls"] == {"iso": "/api/geometry/files/views/iso.png"}
    assert team["preview_glb_url"] == "/api/geometry/files/preview.glb"
