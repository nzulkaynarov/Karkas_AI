"""Tests for "было → станет" proposals: drafting, decisions, transactional apply, roles."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.models import IssueLocation
from karkas_ai.services import eh_table_service, issue_store, proposal_service
from karkas_ai.services.auth import Principal
from karkas_ai.services.proposal_service import ProposalDraftError, draft_opening_proposal

REPO = Path(__file__).resolve().parents[1]
EH_TABLE = "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad/eh_table.csv"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
TOKENS = f"gip:ГИП:{GIP_TOKEN};foreman:Прораб:{FOREMAN_TOKEN}"
GIP = Principal(name="ГИП", role="gip")
FOREMAN = Principal(name="Прораб", role="foreman")


def _repo(tmp_path: Path) -> Path:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "03_DELIVERABLES", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / EH_TABLE).parent.mkdir(parents=True)
    shutil.copy(REPO / EH_TABLE, tmp_path / EH_TABLE)
    return tmp_path


def _o8(repo: Path) -> Any:
    return next(i for i in eh_table_service.list_eh_openings(repo) if i.mark == "О8")


def _issue_with_proposal(repo: Path) -> tuple[int, int]:
    wip = repo / "02_WORK_IN_PROGRESS"
    issue = issue_store.create_issue(
        wip, FOREMAN, title="Фартук упирается в окно", location=IssueLocation(element_mark="О8")
    )
    draft = draft_opening_proposal(repo, "О8", None, None, _o8(repo).sill_mm - 128)
    detail = issue_store.add_proposal(
        wip,
        issue.id,
        FOREMAN,
        element_mark=draft.element_mark,
        record_id=draft.record_id,
        changes=draft.changes,
        impacts=draft.impacts,
        red_zone_note=draft.red_zone_note,
    )
    return issue.id, detail.proposals[0].id


def test_draft_compares_with_current_table_and_writes_nothing(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    before_bytes = (repo / EH_TABLE).read_bytes()
    current = _o8(repo)
    draft = draft_opening_proposal(
        repo, "О8", current.width_mm, current.height_mm + 50, current.sill_mm - 100
    )
    assert draft.element_mark == "О8"
    assert [c.field for c in draft.changes] == ["height_mm", "sill_mm"]  # width unchanged
    assert draft.changes[1].before == current.sill_mm
    assert any("dream_home.ifc" in line for line in draft.impacts)
    assert "конструктор" in draft.red_zone_note
    assert (repo / EH_TABLE).read_bytes() == before_bytes

    with pytest.raises(ProposalDraftError):
        draft_opening_proposal(repo, "О8", current.width_mm, None, None)
    with pytest.raises(ProposalDraftError):
        draft_opening_proposal(repo, "О99", 1000, None, None)


def test_return_and_reject_hand_the_move_back(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    wip = repo / "02_WORK_IN_PROGRESS"
    issue_id, prop_id = _issue_with_proposal(repo)
    with pytest.raises(issue_store.IssueValidationError):
        _issue_with_proposal_on(repo, issue_id)  # one open proposal per issue

    returned = issue_store.decide_proposal(wip, issue_id, prop_id, GIP, "return", "Нужен замер")
    assert returned.status == "open"
    assert returned.proposals[0].status == "returned"
    assert returned.ball is not None and returned.ball.key == "role:foreman"
    with pytest.raises(issue_store.IssueValidationError):
        issue_store.decide_proposal(wip, issue_id, prop_id, GIP, "accept")

    _, second = _issue_with_proposal_on(repo, issue_id)
    rejected = issue_store.decide_proposal(wip, issue_id, second, GIP, "reject")
    assert rejected.proposals[0].status == "rejected"
    assert rejected.status == "open"
    assert rejected.ball is not None and rejected.ball.key == "role:foreman"  # issue author


def _issue_with_proposal_on(repo: Path, issue_id: int) -> tuple[int, int]:
    draft = draft_opening_proposal(repo, "О8", None, _o8(repo).height_mm + 10, None)
    detail = issue_store.add_proposal(
        repo / "02_WORK_IN_PROGRESS",
        issue_id,
        FOREMAN,
        element_mark=draft.element_mark,
        record_id=draft.record_id,
        changes=draft.changes,
        impacts=draft.impacts,
        red_zone_note=draft.red_zone_note,
    )
    return issue_id, detail.proposals[0].id


def _accept(repo: Path) -> tuple[int, int]:
    wip = repo / "02_WORK_IN_PROGRESS"
    issue_id, prop_id = _issue_with_proposal(repo)
    issue_store.decide_proposal(wip, issue_id, prop_id, GIP, "accept")
    return issue_id, prop_id


def _apply(repo: Path, issue_id: int, prop_id: int) -> dict[str, Any]:
    return proposal_service.apply_opening_proposal(
        repo_root=repo,
        wip_dir=repo / "02_WORK_IN_PROGRESS",
        issue_id=issue_id,
        proposal_id=prop_id,
        freecad_cmd=Path("freecadcmd"),
        blender_cmd=Path("blender"),
        status_base_url="http://test/status",
    )


def test_accepted_proposal_records_new_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    issue_id, prop_id = _accept(repo)
    seen: dict[str, Any] = {}

    def fake_refresh(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"packages_rebuilt": ["PKG_04_General_Works (v1.4)"]}

    monkeypatch.setattr(proposal_service, "refresh_eh_derived_artifacts", fake_refresh)
    _apply(repo, issue_id, prop_id)
    assert callable(seen["before_rebuild"])  # the table edit runs inside the transaction
    assert seen["bump_versions"] is True  # changed content is issued as the next draft

    issue = issue_store.get_issue(repo / "02_WORK_IN_PROGRESS", issue_id)
    assert issue.status == "resolved"
    assert issue.resolved_versions == ["PKG_04_General_Works (v1.4)"]
    assert issue.proposals[0].status == "applied"


def test_failed_rebuild_reopens_issue_and_keeps_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    issue_id, prop_id = _accept(repo)
    table_before = (repo / EH_TABLE).read_bytes()

    def failing_unlocked(**_: Any) -> dict[str, Any]:
        raise RuntimeError("FreeCAD crashed")

    monkeypatch.setattr(
        eh_table_service, "_refresh_eh_derived_artifacts_unlocked", failing_unlocked
    )

    def edit_table() -> None:
        path = repo / EH_TABLE
        path.write_bytes(path.read_bytes() + b"broken;row\n")

    monkeypatch.setattr(
        proposal_service,
        "update_eh_openings",
        lambda *_a, **_k: edit_table(),
    )
    with pytest.raises(Exception, match="FreeCAD crashed"):
        _apply(repo, issue_id, prop_id)

    assert (repo / EH_TABLE).read_bytes() == table_before  # edit rolled back with the rebuild
    issue = issue_store.get_issue(repo / "02_WORK_IN_PROGRESS", issue_id)
    assert issue.status == "open"
    assert issue.proposals[0].status == "failed"
    assert "FreeCAD crashed" in issue.proposals[0].error


def test_interrupted_rebuilds_are_failed_on_startup(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    issue_id, _ = _accept(repo)
    assert issue_store.fail_interrupted_proposals(repo / "02_WORK_IN_PROGRESS") == 1
    issue = issue_store.get_issue(repo / "02_WORK_IN_PROGRESS", issue_id)
    assert issue.proposals[0].status == "failed"
    assert "перезапуском" in issue.proposals[0].error


def test_proposal_api_roles_and_base_geometry_lock(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    client = TestClient(create_app(Settings(repo_root=repo, auth_tokens=TOKENS)))
    foreman = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    gip = {"Authorization": f"Bearer {GIP_TOKEN}"}
    created = client.post(
        "/api/issues", data={"title": "О8", "location": '{"element_mark": "О8"}'}, headers=foreman
    ).json()
    sill = _o8(repo).sill_mm

    proposed = client.post(
        f"/api/issues/{created['id']}/proposals",
        json={"element_mark": "О8", "sill_mm": sill - 100, "note": "Опустить окно"},
        headers=foreman,
    )
    assert proposed.status_code == 200, proposed.text
    prop_id = proposed.json()["proposals"][0]["id"]
    same = client.post(
        f"/api/issues/{created['id']}/proposals",
        json={"element_mark": "О8", "sill_mm": sill},
        headers=foreman,
    )
    assert same.status_code == 400

    url = f"/api/issues/{created['id']}/proposals/{prop_id}/decision"
    assert client.post(url, json={"decision": "return"}, headers=foreman).status_code == 403
    assert client.post(url, json={"decision": "accept"}, headers=gip).status_code == 428
    back = client.post(url, json={"decision": "return", "note": "Замерить"}, headers=gip)
    assert back.status_code == 200
    assert back.json()["proposals"][0]["status"] == "returned"
    assert client.post(url, json={"decision": "reject"}, headers=gip).status_code == 409


def test_issue_cannot_be_closed_while_a_proposal_awaits_decision(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    wip = repo / "02_WORK_IN_PROGRESS"
    issue_id, prop_id = _issue_with_proposal(repo)
    with pytest.raises(issue_store.IssueValidationError):
        issue_store.update_issue(wip, issue_id, GIP, status="resolved")
    issue_store.decide_proposal(wip, issue_id, prop_id, GIP, "reject")
    closed = issue_store.update_issue(wip, issue_id, GIP, status="resolved")
    assert closed.status == "resolved"


def test_next_draft_version_is_recorded_before_the_build(tmp_path: Path) -> None:
    assert eh_table_service.next_minor_version("v1.3") == "v1.4"
    assert eh_table_service.next_minor_version("v1.9") == "v1.10"
    assert eh_table_service.next_minor_version("draft") == "draft"

    meta = tmp_path / "03_DELIVERABLES" / "PKG_04_General_Works" / "package_meta.json"
    meta.parent.mkdir(parents=True)
    meta.write_text(
        json.dumps(
            {"current_version": "v1.3", "draft_version": "v1.3", "approved_version": "v1.2"}
        ),
        encoding="utf-8",
    )
    eh_table_service._bump_draft_versions(tmp_path, ["PKG_04_General_Works", "PKG_01_Electrical"])
    data = json.loads(meta.read_text(encoding="utf-8"))
    assert data["draft_version"] == "v1.4"
    assert data["approved_version"] == "v1.2"  # sign-off history is untouched
