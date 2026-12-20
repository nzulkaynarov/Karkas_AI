"""Tests for the Today screen data: LiDAR scan states and the "Что изменилось" feed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.models import RoomPlanPuzzleReport
from karkas_ai.services import issue_store
from karkas_ai.services.activity_service import list_activity
from karkas_ai.services.auth import Principal
from karkas_ai.services.roomplan_service import get_scan, list_scans, mark_scan_applied

GIP = Principal(name="ГИП", role="gip")
SCANS = "02_WORK_IN_PROGRESS/D01_Architecture_Layout/lidar_scans"


def _write_scan(root: Path, scan_id: str, created_at: str, **extra: object) -> None:
    report = RoomPlanPuzzleReport(
        scan_id=scan_id,
        filename=f"{scan_id}.zip",
        room_num=8,
        walls_count=4,
        poka_yoke_notice="±20 мм",
        created_at=created_at,
        **extra,  # type: ignore[arg-type]
    )
    (root / SCANS).mkdir(parents=True, exist_ok=True)
    (root / SCANS / f"{scan_id}.json").write_text(report.model_dump_json(), encoding="utf-8")


def _workspace(root: Path) -> Path:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (root / rel).mkdir(parents=True, exist_ok=True)
    pkg = root / "03_DELIVERABLES" / "PKG_04_General_Works"
    pkg.mkdir(parents=True)
    (pkg / "package_meta.json").write_text(
        json.dumps({"current_version": "v1.3", "updated_at": "2026-12-20T06:36:27+00:00"}),
        encoding="utf-8",
    )
    (root / "01_BASE_GEOMETRY" / "geometry_report.json").write_text(
        json.dumps({"imported_at": "2026-12-18T16:21:26+00:00", "source_file": "dream_home.ifc"}),
        encoding="utf-8",
    )
    _write_scan(root, "lidar-0000000a", "2026-12-19T04:00:00+00:00", demo=True)
    _write_scan(root, "lidar-0000000b", "2026-12-19T08:00:00+00:00")
    return root


def test_scan_listing_and_applied_mark(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    scans = list_scans(root)
    assert [s.scan_id for s in scans] == ["lidar-0000000b", "lidar-0000000a"]
    assert scans[1].demo and not scans[0].demo
    assert scans[0].applied_at is None

    applied = mark_scan_applied("lidar-0000000b", root)
    assert applied.applied_at is not None
    assert get_scan("lidar-0000000b", root).applied_at == applied.applied_at
    with pytest.raises(FileNotFoundError):
        get_scan("../../.env", root)


def test_activity_feed_uses_only_real_records(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    wip = root / "02_WORK_IN_PROGRESS"
    issue_store.create_issue(wip, GIP, title="Открытое — не в ленте")
    closed = issue_store.create_issue(wip, GIP, title="Решённое")
    issue_store.update_issue(wip, closed.id, GIP, status="resolved")

    feed = list_activity(root, root / "01_BASE_GEOMETRY", wip, root / "03_DELIVERABLES")
    kinds = [item.kind for item in feed]
    assert kinds[0] == "issue"  # most recent first
    assert "scan" not in kinds  # demo and not-yet-applied scans stay out
    titles = [item.title for item in feed]
    assert not any("Открытое" in t for t in titles)
    pkg = next(item for item in feed if item.kind == "package")
    assert pkg.title.endswith("· v1.3")
    assert pkg.detail == "Выпущен черновик"
    assert pkg.link == "/documents?pkg=PKG_04_General_Works"

    mark_scan_applied("lidar-0000000b", root)
    feed = list_activity(root, root / "01_BASE_GEOMETRY", wip, root / "03_DELIVERABLES")
    assert any(item.kind == "scan" for item in feed)


def test_today_endpoints_are_readable_by_guest(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    token = "guest-token-0123456789abcdef01"
    cfg = Settings(repo_root=root, auth_tokens=f"guest:Заказчик:{token}", auth_disabled=False)
    client = TestClient(create_app(cfg))
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/activity").status_code == 401
    feed = client.get("/api/activity", headers=headers)
    assert feed.status_code == 200
    assert feed.json()[0]["kind"] == "package"
    scans = client.get("/api/lidar/scans", headers=headers).json()
    assert [s["demo"] for s in scans] == [False, True]


def test_gip_can_dismiss_a_scan(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    gip, foreman = "gip-token-0123456789abcdef0123", "foreman-token-0123456789abcdef"
    tokens = f"gip:ГИП:{gip};foreman:Прораб:{foreman}"
    client = TestClient(create_app(Settings(repo_root=root, auth_tokens=tokens)))
    url = "/api/lidar/scans/lidar-0000000b/dismiss"
    assert client.post(url, headers={"Authorization": f"Bearer {foreman}"}).status_code == 403
    done = client.post(url, headers={"Authorization": f"Bearer {gip}"})
    assert done.status_code == 200
    assert done.json()["dismissed_at"]
    assert get_scan("lidar-0000000b", root).dismissed_at == done.json()["dismissed_at"]
    missing = client.post(
        "/api/lidar/scans/nope/dismiss", headers={"Authorization": f"Bearer {gip}"}
    )
    assert missing.status_code == 404
