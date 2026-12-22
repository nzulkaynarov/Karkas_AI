"""Absence of people never stops the work (owner's rule, 2026-12-21).

The process stays the same: the same steps, gates and decisions. Where the rule names a
party nobody answers for, the ГИП takes the step, and the record says it was taken for the
party. Where there is a person, the usual rule holds: nobody admits their own result, and
an outside party's decision is theirs.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
PNG = [("files", ("plan.png", b"\x89PNG\r\n\x1a\n", "image/png"))]
PASSPORT = "".join(
    f"- **{label}:** {value}\n"
    for label, value in (
        ("Object Name", "Дом у реки"),
        ("Project Code", "KRK-009"),
        ("Project Owner / Architect (ГИП)", "Алишер Юсупов"),
        ("Location / Region", "Ташкентская область"),
        ("Building & Engineering Standards", "ШНК 2.08.01"),
        ("Total Budget Cap", "55 000 $"),
        ("Object Class", "private_house"),
    )
)


def _object(tmp_path: Path) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        f"# Паспорт\n\n{PASSPORT}", "utf-8"
    )
    return Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Прораб Бахтиёр:{FOREMAN_TOKEN}",
        auth_disabled=False,
        object_template=TEMPLATE,
    )


def _task(client: TestClient, **extra: object) -> dict:
    res = client.post(
        "/api/tasks",
        headers=GIP,
        json={
            "title": "Планировка",
            "domain": "D01_Architecture_Layout",
            "stage": "concept",
            "assignee": "role:gip",
            "approver": "role:gip",
            "checks": ["result_files"],
            **extra,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


def test_one_person_does_the_whole_assignment_and_the_record_says_so(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        task = _task(client, signed_by="client")
        handed = client.post(f"/api/tasks/{task['id']}/results", headers=GIP, files=PNG).json()
        assert handed["state"] == "approval" and handed["can_decide"] is True

        admitted = client.post(f"/api/tasks/{task['id']}/approve", headers=GIP, data={"version": 1})
        assert admitted.status_code == 200, admitted.text
        detail = admitted.json()
        event = next(e for e in detail["events"] if e["kind"] == "approved")
        assert event["data"]["stand_in"] is True
        assert "свой результат" in event["body"] and "другого участника" in event["body"]

        # Nobody in the team signs as the client: the work does not wait for them.
        assert detail["state"] == "signing" and detail["signer_name"] is None
        assert detail["can_stand_in"] is True and detail["can_enter_signature"] is False
        foreman = client.post(
            f"/api/tasks/{task['id']}/sign", headers=FOREMAN, data={"decision": "signed"}
        )
        assert foreman.status_code == 403 and "решает ГИП" in foreman.json()["detail"]

        signed = client.post(
            f"/api/tasks/{task['id']}/sign", headers=GIP, data={"decision": "signed"}
        )
        assert signed.status_code == 200, signed.text
        detail = signed.json()
        assert detail["state"] == "signed"
        signature = detail["results"][0]["signature"]
        # The record never reads as if the client signed.
        assert signature["stand_in"] is True and signature["proof"] == []
        assert signature["signer_name"] == "Алишер Юсупов (за сторону: человека нет)"
        assert signature["how"] == "Решил Алишер Юсупов за сторону: человека в команде нет"
        event = next(e for e in detail["events"] if e["kind"] == "signed")
        assert event["data"]["stand_in"] is True and event["data"]["entered"] is False


def test_with_another_person_the_usual_rule_holds(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        task = _task(client)
        client.post(f"/api/tasks/{task['id']}/results", headers=GIP, files=PNG)
        added = client.post(
            "/api/team/members",
            headers=GIP,
            json={"kind": "person", "name": "Рустам Каримов", "works_as": "ГИП", "access": "lead"},
        )
        assert added.status_code == 200, added.text
        # Someone else leads the object now: the author does not admit their own result.
        refused = client.post(f"/api/tasks/{task['id']}/approve", headers=GIP, data={"version": 1})
        assert refused.status_code == 403
        assert "Свой результат не допускают" in refused.json()["detail"]


def test_the_gip_decides_on_the_stage_result_for_a_party_without_a_person(
    tmp_path: Path,
) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        assert client.post("/api/object/gates/intake/send", headers=GIP).status_code == 200
        gate = client.get("/api/object/gates/intake", headers=GIP).json()
        (signer,) = gate["signers"]
        assert signer["state"] == "no_member" and signer["member_name"] is None
        assert signer["can_stand_in"] is True and signer["can_enter"] is False
        waiting = client.get("/api/object/awaiting-signature", headers=GIP).json()
        assert [(w["stage"], w["member_name"], w["own"]) for w in waiting] == [
            ("intake", None, False)
        ]
        seen = client.get("/api/object/gates/intake", headers=FOREMAN).json()
        assert seen["signers"][0]["can_stand_in"] is False
        foreman = client.post(
            "/api/object/gates/intake/sign",
            headers=FOREMAN,
            data={"signer": "client", "decision": "signed"},
        )
        assert foreman.status_code == 403 and "решает ГИП" in foreman.json()["detail"]

        done = client.post(
            "/api/object/gates/intake/sign",
            headers=GIP,
            data={"signer": "client", "decision": "signed"},
        )
        assert done.status_code == 200, done.text
        gate = done.json()
        assert gate["state"] == "done" and gate["package"]["status"] == "signed"
        (signer,) = gate["signers"]
        assert signer["state"] == "signed" and signer["signature"]["stand_in"] is True
        assert "за сторону" in signer["signature"]["how"]
        # Never shown as the party's own signature.
        assert signer["state_label"] == "Принято за сторону"

        # Code moved the object; the history names who decided and that it was for the party.
        stage = client.get("/api/object/stage", headers=GIP).json()
        assert stage["current"] == "brief"
        moved = stage["history"][-1]
        assert "Алишер Юсупов (за сторону: человека нет)" in moved["by_name"]
        assert "подписан снаружи" not in moved["note"]
        assert "за сторону без человека решил ГИП" in moved["note"]


def test_the_gip_returns_the_stage_result_for_a_party_without_a_person(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        assert client.post("/api/object/gates/intake/send", headers=GIP).status_code == 200
        back = client.post(
            "/api/object/gates/intake/sign",
            headers=GIP,
            data={"signer": "client", "decision": "returned", "note": "Укажите адрес полностью"},
        )
        assert back.status_code == 200, back.text
        gate = back.json()
        assert gate["package"]["status"] == "returned" and gate["can_send"] is True
        assert gate["signers"][0]["state"] == "returned"
        assert gate["signers"][0]["state_label"] == "Возвращено за сторону"

        # The return opened an issue that names who returned the package.
        (listed,) = client.get("/api/issues", headers=GIP).json()
        issue = client.get(f"/api/issues/{listed['id']}", headers=GIP).json()
        assert "Вернул: Алишер Юсупов" in issue["description"]
