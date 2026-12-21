"""Who is at work (plan package К10): the deploy script waits for them before a restart."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import activity
from karkas_ai.services.auth import Principal

GIP_TOKEN = "gip-token-0123456789abcdef0123"
GUEST_TOKEN = "guest-token-0123456789abcdef01"


def test_recent_people_by_last_request() -> None:
    activity.clear()
    activity.touch(Principal(name="Алишер", role="gip"), now=100.0)
    activity.touch(Principal(name="Бахтиёр", role="foreman"), now=500.0)
    activity.touch(Principal(name="Алишер", role="gip"), now=650.0)
    assert activity.recent(600, now=700.0) == [
        {"name": "Алишер", "seconds_ago": 50},
        {"name": "Бахтиёр", "seconds_ago": 200},
    ]
    assert activity.recent(60, now=700.0) == [{"name": "Алишер", "seconds_ago": 50}]
    activity.clear()


def test_endpoint_answers_this_host_only(tmp_path: Path) -> None:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    cfg = Settings(
        repo_root=tmp_path, auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN}", auth_disabled=False
    )
    activity.clear()
    app = create_app(cfg)
    remote = TestClient(app)  # the test client's address is not loopback
    remote.get("/api/passport", headers={"Authorization": f"Bearer {GIP_TOKEN}"})
    assert remote.get("/api/ops/activity").status_code == 404

    local = TestClient(app, client=("127.0.0.1", 50000))
    state = local.get("/api/ops/activity").json()
    assert [p["name"] for p in state["people"]] == ["Алишер Юсупов"]
    assert state["active_jobs"] == 0
    activity.clear()


def test_restart_is_announced_by_this_host_and_read_by_everyone_signed_in(tmp_path: Path) -> None:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    cfg = Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN};guest:Заказчик:{GUEST_TOKEN}",
        auth_disabled=False,
    )
    activity.clear()
    app = create_app(cfg)
    remote = TestClient(app)
    local = TestClient(app, client=("127.0.0.1", 50000))
    guest = {"Authorization": f"Bearer {GUEST_TOKEN}"}
    gip = {"Authorization": f"Bearer {GIP_TOKEN}"}
    at = "2026-12-21T18:30:00+05:00"

    assert remote.get("/api/ops/restart").status_code == 401
    assert remote.get("/api/ops/restart", headers=guest).json() == {"at": None}
    # Nobody but the deploy script on this host announces it, not even the ГИП.
    assert remote.put("/api/ops/restart", json={"at": at}, headers=gip).status_code == 404
    assert local.put("/api/ops/restart", json={"at": "2026-12-21T18:30:00"}).status_code == 422

    assert local.put("/api/ops/restart", json={"at": at}).status_code == 200
    shown = remote.get("/api/ops/restart", headers=guest).json()["at"]
    assert shown.startswith("2026-12-21T13:30:00") or shown.startswith("2026-12-21T18:30:00+05")

    assert remote.delete("/api/ops/restart", headers=gip).status_code == 404
    assert local.delete("/api/ops/restart").status_code == 200
    assert remote.get("/api/ops/restart", headers=guest).json() == {"at": None}
    activity.clear()
