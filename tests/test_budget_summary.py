"""Plan К6: an unreadable budget summary is an explicit error, never a quiet rebuild."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings

GIP_TOKEN = "gip-token-0123456789abcdef0123"


def test_an_unreadable_summary_is_reported_and_left_as_it_is(tmp_path: Path) -> None:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    summary = tmp_path / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json"
    summary.parent.mkdir()
    summary.write_text('{"grand_total_usd": "много"', "utf-8")
    cfg = Settings(
        repo_root=tmp_path, auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN}", auth_disabled=False
    )
    client = TestClient(create_app(cfg))
    res = client.get("/api/budget", headers={"Authorization": f"Bearer {GIP_TOKEN}"})
    assert res.status_code == 409
    assert "Сводка сметы не читается" in res.json()["detail"]
    assert summary.read_text("utf-8") == '{"grand_total_usd": "много"'
