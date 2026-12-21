"""The reviewer's place (plan package 3.5).

An outside reviewer (independent control, expertise, a state body) works in the portal
under their own sign-in: they read the whole object, get «пакет ждёт вашей подписи», open
the package by its link and sign it — or return it with the norm, the place and the
deadline — without asking for anything outside the portal. Everything else is the team's.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.db import transaction
from karkas_ai.db.schema import notifications as notifications_table
from karkas_ai.services import notifications

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
TOKENS = f"gip:Алишер Юсупов:{GIP_TOKEN}"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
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
    # The first stage signed by independent control, so a reviewer signs it.
    data = json.loads(TEMPLATE.read_text("utf-8"))
    next(s for s in data["stages"] if s["key"] == "intake")["signed_by"] = ["control"]
    template = tmp_path / "template.json"
    template.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    return Settings(
        repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False, object_template=template
    )


def _reviewer(client: TestClient) -> None:
    """The ГИП adds the controller; the controller signs in by their personal link."""
    res = client.post(
        "/api/team/members",
        headers=GIP,
        json={
            "name": "Олег Ли",
            "works_as": "Независимый контроль",
            "access": "reviewer",
            "signs_as": "control",
        },
    )
    assert res.status_code == 200, res.text
    member = next(m for m in res.json()["members"] if m["name"] == "Олег Ли")
    link = client.post(f"/api/team/members/{member['id']}/invite", headers=GIP).json()["link"]
    token = link.rsplit("/join/", 1)[1]
    client.cookies.clear()
    joined = client.post("/api/auth/join", json={"token": token, "name": "Олег Ли"})
    assert joined.status_code == 200, joined.text


def _messages(person: str) -> list[dict]:
    with transaction() as conn:
        return [
            dict(r)
            for r in conn.execute(
                select(notifications_table).where(notifications_table.c.person == person)
            ).mappings()
        ]


def test_the_reviewer_opens_the_package_by_its_link_and_signs_it(tmp_path: Path) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        _reviewer(client)
        me = client.get("/api/auth/me").json()
        assert me["access"] == "reviewer" and me["role_label"] == "Проверяет"
        person = me["party"]

        # Reads the whole object, writes nothing of the team's.
        assert client.get("/api/object/gates/intake").status_code == 200
        assert client.get("/api/tasks").status_code == 200
        assert client.get("/api/object/awaiting-signature").json() == []
        refused = client.post("/api/ai/chat", json={"message": "привет"})
        assert refused.status_code == 403 and "Проверяющий" in refused.json()["detail"]
        assert client.post("/api/lidar/demo").status_code == 403

        asyncio.run(notifications.tick(cfg))  # notifications start
        assert client.post("/api/object/gates/intake/send", headers=GIP).status_code == 200
        asyncio.run(notifications.tick(cfg))
        (message,) = [m for m in _messages(person) if m["event"].startswith("sign:")]
        assert message["title"] == "Пакет ждёт вашей подписи: итог стадии «Обращение»"
        assert message["link"] == "/gates/intake"
        asyncio.run(notifications.tick(cfg))  # one message per event
        assert len([m for m in _messages(person) if m["event"].startswith("sign:")]) == 1

        (waiting,) = client.get("/api/object/awaiting-signature").json()
        assert waiting["own"] is True and waiting["signer_label"] == "Независимый контроль"
        gate = client.get(waiting["link"].replace("/gates/", "/api/object/gates/")).json()
        (signer,) = gate["signers"]
        assert signer["can_sign"] is True and signer["can_enter"] is False
        assert gate["parts"] and all(f["url"] for p in gate["parts"] for f in p["files"])
        for part in gate["parts"]:
            for f in part["files"]:
                assert client.get(f["url"]).status_code == 200  # nothing to ask outside
        assert client.get(gate["package"]["inventory_url"]).status_code == 200
        # The sent version is what the page shows them: its kept copies open too (plan К7).
        sent = [f for p in gate["package"]["parts"] for f in p["files"]]
        assert sent and all("/packages/1/files/" in f["url"] for f in sent)
        assert all(client.get(f["url"]).status_code == 200 for f in sent)

        # A return carries the norm, the place and the deadline into the issue.
        back = client.post(
            "/api/object/gates/intake/sign",
            data={
                "signer": "control",
                "decision": "returned",
                "note": "Не указан класс ответственности",
                "norm": "ШНК 1.03.01, п. 4.2",
                "place": "Паспорт объекта, раздел «Нормы»",
                "due": "2026-12-28",
            },
        )
        assert back.status_code == 200, back.text
        (issue,) = client.get("/api/issues").json()
        detail = client.get(f"/api/issues/{issue['id']}").json()
        assert "Норма: ШНК 1.03.01, п. 4.2" in detail["description"]
        assert "Место: Паспорт объекта" in detail["description"]
        assert "Срок устранения: 28.12.2026" in detail["description"]
        assert client.get("/api/object/awaiting-signature").json() == []

        # The next version: the reviewer signs under their own sign-in, no proof needed.
        assert client.post("/api/object/gates/intake/send", headers=GIP).status_code == 200
        signed = client.post(
            "/api/object/gates/intake/sign", data={"signer": "control", "decision": "signed"}
        )
        assert signed.status_code == 200, signed.text
        assert signed.json()["state"] == "done"
        stage = client.get("/api/object/stage", headers=GIP).json()
        assert stage["current"] == "brief"
        assert stage["history"][0]["by_name"] == "Независимый контроль: Олег Ли"
