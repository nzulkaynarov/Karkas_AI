"""Tests for location-bound issues: store, HTTP API, legacy RFC adapter and role parity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.models import IssueLocation, ProposalChange
from karkas_ai.services import issue_store
from karkas_ai.services.auth import Principal
from karkas_ai.services.rfc_service import create_rfc, list_rfcs, update_rfc_status

GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GUEST_TOKEN = "guest-token-0123456789abcdef01"
TOKENS = (
    f"gip:Нурбек (ГИП):{GIP_TOKEN};"
    f"foreman:Прораб Алишер:{FOREMAN_TOKEN};"
    f"guest:Заказчик:{GUEST_TOKEN}"
)
GIP = Principal(name="Нурбек (ГИП)", role="gip")
FOREMAN = Principal(name="Прораб Алишер", role="foreman")
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _wip(tmp_path: Path) -> Path:
    wip = tmp_path / "02_WORK_IN_PROGRESS"
    wip.mkdir(parents=True, exist_ok=True)
    return wip


def _client(tmp_path: Path) -> TestClient:
    for rel in ("00_MASTER_CONTEXT", "02_WORK_IN_PROGRESS", "03_DELIVERABLES", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    cfg = Settings(repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False)
    return TestClient(create_app(cfg))


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_issue_lifecycle_in_store(tmp_path: Path) -> None:
    wip = _wip(tmp_path)
    created = issue_store.create_issue(
        wip,
        FOREMAN,
        title="Окно О8: фартук кухни упирается в низ проёма",
        description="Низ окна по замеру 988 мм.",
        location=IssueLocation(room_num=8, element_mark="О8", plan_x_mm=25400.0, plan_y_mm=-3100.0),
        attachments=[("site.png", "image/png", PNG_BYTES)],
    )
    assert created.number == "№1"
    assert created.status == "open"
    assert created.ball is not None and created.ball.key == "role:gip"
    assert created.location.element_mark == "О8"
    assert created.events[0].kind == "created"
    assert created.events[0].attachments[0].url.startswith("/api/issues/attachments/issue1_")

    # The ГИП sees it as their move, the foreman as waiting on others.
    assert [i.id for i in issue_store.list_issues(wip, GIP, mine=True)] == [1]
    assert issue_store.list_issues(wip, FOREMAN, mine=True) == []
    assert issue_store.list_issues(wip, GIP, status="active")[0].ball_is_mine

    talked = issue_store.add_comment(
        wip,
        1,
        GIP,
        "Мебельщик, оцените вариант с опусканием окна.",
        pass_ball_to="domain:D04_Custom_Fabrication",
    )
    assert talked.ball is not None and talked.ball.label == "Мебель и изделия"
    assert [e.kind for e in talked.events] == ["created", "comment", "ball"]
    assert talked.comment_count == 1
    assert {p.key for p in talked.participants} >= {"role:foreman", "role:gip"}

    proposed = issue_store.add_proposal(
        wip,
        1,
        FOREMAN,
        element_mark="О8",
        record_id="EH_E1_Wall_04_Opening_03",
        changes=[ProposalChange(field="sill_mm", label="низ", before=988, after=860)],
        impacts=["Модель дома"],
        red_zone_note="",
    )
    assert proposed.status == "proposed"
    assert proposed.proposal_id == str(proposed.proposals[0].id)
    assert proposed.ball is not None and proposed.ball.key == "role:gip"
    assert proposed.events[-2].body == "О8: низ 988 → 860 мм"

    issue_store.decide_proposal(wip, 1, proposed.proposals[0].id, GIP, "reject")
    resolved = issue_store.update_issue(wip, 1, GIP, status="resolved", note="Принято")
    assert resolved.status == "resolved"
    assert issue_store.list_issues(wip, GIP, status="active") == []
    assert issue_store.list_issues(wip, GIP, room_num=8, element_mark="О8")[0].id == 1


def test_store_rejects_unknown_party_and_bad_attachment(tmp_path: Path) -> None:
    wip = _wip(tmp_path)
    with pytest.raises(issue_store.IssueValidationError):
        issue_store.create_issue(wip, GIP, title="X", ball="user:somebody")
    with pytest.raises(issue_store.IssueValidationError):
        issue_store.create_issue(wip, GIP, title="X", attachments=[("run.exe", "", b"MZ")])
    with pytest.raises(issue_store.IssueValidationError):
        issue_store.create_issue(wip, GIP, title="   ")
    with pytest.raises(issue_store.IssueNotFoundError):
        issue_store.get_issue(wip, 404)


def test_legacy_register_is_imported_once(tmp_path: Path) -> None:
    wip = _wip(tmp_path)
    (wip / "rfc_register.json").write_text(
        json.dumps(
            [
                {
                    "id": "RFC-001",
                    "title": "Вынос вытяжки на 250 мм",
                    "description": "Котельная",
                    "origin_domain": "D03_MEP_HVAC_Plumbing",
                    "affected_domains": ["D03_MEP_HVAC_Plumbing"],
                    "red_zone": True,
                    "status": "approved",
                    "author": "Мастер",
                    "created_at": "2026-12-18T10:00:00+00:00",
                    "updated_at": "2026-12-18T10:00:00+00:00",
                }
            ]
        ),
        encoding="utf-8",
    )
    issues = issue_store.list_issues(wip)
    assert len(issues) == 1
    assert issues[0].status == "proposed"
    assert issues[0].red_zone
    assert not (wip / "rfc_register.json").exists()
    assert (wip / "rfc_register.json.migrated").exists()
    assert len(issue_store.list_issues(wip)) == 1


def test_legacy_rfc_adapter_round_trip(tmp_path: Path) -> None:
    wip = _wip(tmp_path)
    rfc = create_rfc(
        wip_dir=wip,
        title="Проверить высоту фартука",
        description="Окно О8",
        origin_domain="D04_Custom_Fabrication",
        affected_domains=["D01_Architecture_Layout", "D04_Custom_Fabrication"],
        red_zone=False,
        author="Прораб",
        photo_filename="o8.jpg",
        photo_bytes=PNG_BYTES,
    )
    assert rfc.id == "RFC-001"
    assert rfc.photo_url and rfc.photo_url.startswith("/api/issues/attachments/")
    assert list_rfcs(wip)[0].id == "RFC-001"
    assert update_rfc_status(wip, "RFC-001", "resolved").status == "resolved"
    assert issue_store.get_issue(wip, 1).status == "resolved"
    with pytest.raises(FileNotFoundError):
        update_rfc_status(wip, "RFC-999", "open")


def test_issue_http_api_and_role_parity(tmp_path: Path) -> None:
    client = _client(tmp_path)
    location = {"room_num": 8, "element_mark": "О8", "plan_x_mm": 25400, "plan_y_mm": -3100}

    # Guest is read-only, exactly as for RFCs.
    denied = client.post("/api/issues", data={"title": "x"}, headers=_bearer(GUEST_TOKEN))
    assert denied.status_code == 403

    created = client.post(
        "/api/issues",
        data={
            "title": "Окно О8: фартук",
            "description": "Низ окна 988 мм",
            "location": json.dumps(location),
        },
        files=[("files", ("o8.png", PNG_BYTES, "image/png"))],
        headers=_bearer(FOREMAN_TOKEN),
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["author_name"] == "Прораб Алишер"
    assert body["location"]["element_mark"] == "О8"
    att_url = body["events"][0]["attachments"][0]["url"]

    mine = client.get("/api/issues?mine=true", headers=_bearer(GIP_TOKEN)).json()
    assert [i["id"] for i in mine] == [body["id"]]
    assert mine[0]["ball_is_mine"] is True

    comment = client.post(
        f"/api/issues/{body['id']}/comments",
        data={"body": "Посмотрю на месте", "pass_ball_to": "role:foreman"},
        headers=_bearer(GIP_TOKEN),
    )
    assert comment.status_code == 200
    assert comment.json()["ball"]["key"] == "role:foreman"

    reply = client.post(
        f"/api/issues/{body['id']}/comments",
        data={"body": "Фото с другого ракурса"},
        files=[("files", ("o8b.png", PNG_BYTES, "image/png"))],
        headers=_bearer(FOREMAN_TOKEN),
    )
    assert reply.status_code == 200
    assert reply.json()["attachment_count"] == 2

    patched = client.patch(
        f"/api/issues/{body['id']}",
        json={"ball": "role:gip", "note": "Готово к решению"},
        headers=_bearer(FOREMAN_TOKEN),
    )
    assert patched.status_code == 200
    assert patched.json()["ball"]["label"] == "ГИП"

    bad_party = client.patch(
        f"/api/issues/{body['id']}", json={"ball": "user:x"}, headers=_bearer(GIP_TOKEN)
    )
    assert bad_party.status_code == 400

    guest_read = client.get(f"/api/issues/{body['id']}", headers=_bearer(GUEST_TOKEN))
    assert guest_read.status_code == 200
    assert client.get(att_url, headers=_bearer(GUEST_TOKEN)).status_code == 200
    assert client.get(att_url).status_code == 401
    assert (
        client.get("/api/issues/attachments/..%2F.env", headers=_bearer(GIP_TOKEN)).status_code
        == 404
    )
    assert client.get("/api/issues/999", headers=_bearer(GIP_TOKEN)).status_code == 404

    parties = client.get("/api/issues/parties", headers=_bearer(GUEST_TOKEN)).json()
    assert {"key": "domain:D02_Electrical_Automation", "label": "Электрика"} in parties

    # The legacy RFC list shows the same record.
    rfcs = client.get("/api/rfcs", headers=_bearer(GUEST_TOKEN)).json()
    assert rfcs[0]["id"] == f"RFC-{body['id']:03d}"


def test_retry_with_same_client_id_does_not_duplicate(tmp_path: Path) -> None:
    wip = _wip(tmp_path)
    first = issue_store.create_issue(wip, FOREMAN, title="Без связи", client_id="dev-1")
    again = issue_store.create_issue(
        wip,
        FOREMAN,
        title="Без связи",
        client_id="dev-1",
        attachments=[("a.png", "image/png", PNG_BYTES)],
    )
    assert again.id == first.id
    assert again.attachment_count == 0  # the retry adds nothing
    other = issue_store.create_issue(wip, FOREMAN, title="Другое", client_id="dev-2")
    assert other.id != first.id
    assert len(issue_store.list_issues(wip)) == 2
