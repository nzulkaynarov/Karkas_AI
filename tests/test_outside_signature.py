"""The eight steps of an assignment and the outside signature (plan package 3.2).

Inside the firm a result is admitted, never by its author; outside, the party the template
names signs it: a reviewer under their own sign-in, the client or a state body entered for
them with proof. No member of the firm can sign.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services.auth import required_role

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
PNG = [("files", ("plan.png", b"\x89PNG\r\n\x1a\n", "image/png"))]


def _object(tmp_path: Path) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        "# Паспорт\n\n- **Object Name:** Дом у реки\n", "utf-8"
    )
    return Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Прораб Бахтиёр:{FOREMAN_TOKEN}",
        auth_disabled=False,
        object_template=TEMPLATE,
    )


def _add(client: TestClient, **body: object) -> dict:
    res = client.post("/api/team/members", headers=GIP, json={"kind": "person", **body})
    assert res.status_code == 200, res.text
    return next(m for m in res.json()["members"] if m["name"] == body["name"])


def _sign_in(client: TestClient, member_id: int, name: str) -> None:
    link = client.post(f"/api/team/members/{member_id}/invite", headers=GIP).json()["link"]
    client.cookies.clear()
    token = link.rsplit("/join/", 1)[1]
    assert client.post("/api/auth/join", json={"token": token, "name": name}).status_code == 200


def _task(client: TestClient, signed_by: str, **extra: object) -> dict:
    res = client.post(
        "/api/tasks",
        headers=GIP,
        json={
            "title": "Перемычки и проёмы",
            "domain": "D02_Electrical_Automation",
            "stage": "project",
            "assignee": "domain:D02_Electrical_Automation",
            "checks": ["result_files"],
            "signed_by": signed_by,
            **extra,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


def _hand_in_and_admit(client: TestClient, tid: int) -> dict:
    handed = client.post(f"/api/tasks/{tid}/results", headers=GIP, files=PNG).json()
    assert handed["state"] == "approval" and handed["step"] == 5  # Проверка
    admitted = client.post(
        f"/api/tasks/{tid}/approve", headers=GIP, data={"version": handed["latest_version"]}
    )
    assert admitted.status_code == 200, admitted.text
    return admitted.json()


def test_the_author_never_admits_their_own_result(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        # The rule holds wherever there is someone else to admit (tests/test_stand_in.py is
        # the other case: one person on the object).
        lead = _add(client, name="Рустам Каримов", works_as="Архитектор", access="lead")
        same = client.post(
            "/api/tasks",
            headers=GIP,
            json={
                "title": "Планировка",
                "domain": "D01_Architecture_Layout",
                "stage": "concept",
                "assignee": "role:gip",
                "approver": "role:gip",
            },
        )
        assert same.status_code == 400 and "не допускает свой результат" in same.json()["detail"]

        task = client.post(
            "/api/tasks",
            headers=GIP,
            json={
                "title": "Планировка",
                "domain": "D01_Architecture_Layout",
                "stage": "concept",
                "assignee": "role:gip",
                "approver": f"member:{lead['id']}",
                "checks": ["result_files"],
            },
        ).json()
        _sign_in(client, lead["id"], "Рустам Каримов")
        handed = client.post(f"/api/tasks/{task['id']}/results", files=PNG).json()
        assert handed["can_decide"] is True  # he is named to admit it...
        refused = client.post(f"/api/tasks/{task['id']}/approve", data={"version": 1})
        assert refused.status_code == 403  # ...but it is his own work
        assert "Свой результат не допускают" in refused.json()["detail"]


def test_internal_work_ends_at_the_internal_check(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        task = _task(client, "none")
        assert task["steps"] == 6 and task["signed_by_label"].startswith("Не подписывается")
        done = _hand_in_and_admit(client, task["id"])
        assert done["state"] == "approved" and done["step"] == 6 and done["ball"] is None
        assert done["state_label"] == "Допущено"


def test_the_reviewer_signs_under_their_own_sign_in_or_returns_with_notes(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        oleg = _add(
            client,
            name="Олег Ли",
            works_as="Независимый строительный контроль",
            access="reviewer",
            signs_as="control",
        )
        task = _task(client, "control")
        assert task["steps"] == 8 and task["signed_by_label"] == "Независимый контроль"
        tid = task["id"]
        waiting = _hand_in_and_admit(client, tid)
        assert waiting["state"] == "signing" and waiting["step"] == 7
        assert waiting["ball"]["key"] == f"member:{oleg['id']}"
        assert waiting["signer_name"] == "Олег Ли"
        # The firm never signs: neither the one who leads the object nor the foreman.
        assert waiting["can_sign"] is False and waiting["can_enter_signature"] is False
        for who in (GIP, FOREMAN):
            refused = client.post(
                f"/api/tasks/{tid}/sign", headers=who, data={"decision": "signed"}
            )
            assert refused.status_code == 403

        _sign_in(client, oleg["id"], "Олег Ли")
        mine = client.get(f"/api/tasks/{tid}").json()
        assert mine["can_sign"] is True and mine["my_turn"] is True
        no_note = client.post(f"/api/tasks/{tid}/sign", data={"decision": "returned"})
        assert no_note.status_code == 400
        back = client.post(
            f"/api/tasks/{tid}/sign",
            data={"decision": "returned", "note": "Нет расчёта перемычки над О8"},
        ).json()
        assert back["state"] == "work" and back["results"][0]["status"] == "returned"
        assert back["results"][0]["signature"]["decision"] == "returned"

        client.cookies.clear()
        again = _hand_in_and_admit(client, tid)
        assert again["latest_version"] == 2 and again["state"] == "signing"
        _sign_in(client, oleg["id"], "Олег Ли")
        signed = client.post(f"/api/tasks/{tid}/sign", data={"decision": "signed"}).json()
        assert signed["state"] == "signed" and signed["step"] == 8 and signed["ball"] is None
        result = signed["results"][0]
        assert result["made_by"] == "Электрика" and result["entered_by"] == "Алишер Юсупов"
        assert result["approved_by"] == "Алишер Юсупов"
        assert result["signature"]["signer_name"] == "Олег Ли"
        assert result["signature"]["how"] == "Подписал в портале"

        client.cookies.clear()
        (doc,) = client.get("/api/tasks/results", headers=GIP).json()
        assert doc["signed_by_name"] == "Олег Ли" and doc["approved_by"] == "Алишер Юсупов"


def test_the_clients_signature_is_entered_for_them_with_proof(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        firm = client.post(
            "/api/team/members",
            headers=GIP,
            json={"name": "Дильшод Юсупов", "access": "section", "signs_as": "client"},
        )
        assert firm.status_code == 409  # a member of the firm never signs for an outside party

        _add(client, name="Азиз Рахимов", works_as="Заказчик", access="client", signs_as="client")
        task = _task(client, "client")
        tid = task["id"]
        waiting = _hand_in_and_admit(client, tid)
        assert waiting["state"] == "signing" and waiting["can_enter_signature"] is True
        bare = client.post(f"/api/tasks/{tid}/sign", headers=GIP, data={"decision": "signed"})
        assert bare.status_code == 400 and "как получено" in bare.json()["detail"]
        no_proof = client.post(
            f"/api/tasks/{tid}/sign",
            headers=GIP,
            data={"decision": "signed", "via": "telegram", "on": "2026-12-21"},
        )
        assert no_proof.status_code == 400 and "подтверждение" in no_proof.json()["detail"]
        signed = client.post(
            f"/api/tasks/{tid}/sign",
            headers=GIP,
            data={"decision": "signed", "via": "telegram", "on": "2026-12-21"},
            files=[("files", ("подпись.jpg", b"\xff\xd8\xff", "image/jpeg"))],
        ).json()
        sig = signed["results"][0]["signature"]
        assert signed["state"] == "signed" and sig["signer_name"] == "Азиз Рахимов"
        assert sig["how"] == "Внёс Алишер Юсупов · получено в Telegram, 21 декабря"
        proof = client.get(sig["proof"][0]["url"], headers=GIP)
        assert proof.status_code == 200 and proof.content == b"\xff\xd8\xff"

    assert required_role("POST", "/api/tasks/7/sign") == "foreman"
    assert required_role("GET", "/api/signatures/3/proof/a.jpg") == "foreman"
