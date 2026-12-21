"""Small fixes from the comparison with the reference process (plan package 3.7).

Э2 an issue is closed by its author or the lead; whoever holds the move marks it fixed and
the move goes back to the author. Э3 due date, «affects price / time», an overdue reminder.
Э4 «the move came to you» cannot be switched off. Э5 the move goes only to a party a
person answers for. Э7 admission time and rework with its reason.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import notifications

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GUEST_TOKEN = "guest-token-0123456789abcdef01"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}


def _client(tmp_path: Path) -> tuple[TestClient, Settings]:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт\n", "utf-8")
    cfg = Settings(
        repo_root=tmp_path,
        auth_tokens=(
            f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Бахтиёр Каримов:{FOREMAN_TOKEN};"
            f"guest:Азиз Рахимов:{GUEST_TOKEN}"
        ),
        auth_disabled=False,
        object_template=TEMPLATE,
    )
    return TestClient(create_app(cfg)), cfg


def _issue(client: TestClient, headers: dict[str, str], **form: Any) -> dict[str, Any]:
    res = client.post("/api/issues", headers=headers, data={"title": "Розетки у острова", **form})
    assert res.status_code == 200, res.text
    return res.json()


def _electrician(client: TestClient) -> TestClient:
    """A team member who leads «Электрика» signs in by their personal link."""
    res = client.post(
        "/api/team/members",
        headers=GIP,
        json={
            "name": "Дильшод Юсупов",
            "works_as": "Электрик",
            "access": "section",
            "sections": ["D02_Electrical_Automation"],
        },
    )
    assert res.status_code == 200, res.text
    member = next(m for m in res.json()["members"] if m["name"] == "Дильшод Юсупов")
    link = client.post(f"/api/team/members/{member['id']}/invite", headers=GIP).json()["link"]
    person = TestClient(client.app)
    joined = person.post(
        "/api/auth/join", json={"token": link.rsplit("/join/", 1)[1], "name": "Дильшод Юсупов"}
    )
    assert joined.status_code == 200, joined.text
    return person


def test_only_the_author_or_the_lead_closes_and_fixed_goes_back_to_the_author(
    tmp_path: Path,
) -> None:
    client, _ = _client(tmp_path)
    with client:
        electrician = _electrician(client)
        issue = _issue(client, FOREMAN, ball="domain:D02_Electrical_Automation")
        url = f"/api/issues/{issue['id']}"
        assert issue["can_close"] is True
        assert electrician.get(url).json()["can_close"] is False

        # The electrician holds the move: he cannot close it, he marks it fixed.
        closed = electrician.patch(url, json={"status": "resolved"})
        assert closed.status_code == 403
        assert "автор или ведущий" in closed.json()["detail"]
        fixed = electrician.patch(url, json={"status": "fixed"}).json()
        assert fixed["status"] == "fixed"
        assert fixed["ball"]["key"] == "role:foreman", "the author checks the fix"
        # Still in work until the author accepts it.
        active = client.get("/api/issues?status=active", headers=GIP).json()
        assert [i["id"] for i in active] == [issue["id"]]

        done = client.patch(url, headers=FOREMAN, json={"status": "resolved"}).json()
        assert done["status"] == "resolved"
        # The lead may reopen and close any issue.
        assert client.patch(url, headers=GIP, json={"status": "open"}).status_code == 200


def test_due_date_flags_and_the_overdue_reminder(tmp_path: Path) -> None:
    client, cfg = _client(tmp_path)
    with client:
        late = (date.today() - timedelta(days=2)).isoformat()
        issue = _issue(
            client,
            GIP,
            ball="role:foreman",
            due_date=late,
            affects_price="true",
        )
        assert issue["due_date"] == late and issue["overdue"] is True
        assert issue["affects_price"] is True and issue["affects_time"] is False

        url = f"/api/issues/{issue['id']}"
        # Only the author or the lead sets the date and the flags.
        refused = client.patch(url, headers=FOREMAN, json={"affects_time": True})
        assert refused.status_code == 403
        changed = client.patch(url, headers=GIP, json={"affects_time": True}).json()
        assert changed["affects_time"] is True and changed["due_date"] == late

        asyncio.run(notifications.tick(cfg))
        asyncio.run(notifications.tick(cfg))
        items = client.get("/api/notifications", headers=FOREMAN).json()["items"]
        overdue = [n for n in items if n["title"].startswith("Просрочено")]
        assert len(overdue) == 1, "once per due date"
        assert overdue[0]["link"] == url.removeprefix("/api")

        cleared = client.patch(url, headers=GIP, json={"due_date": ""}).json()
        assert cleared["due_date"] is None and cleared["overdue"] is False


def test_the_move_message_cannot_be_switched_off(tmp_path: Path) -> None:
    client, cfg = _client(tmp_path)
    with client:
        asyncio.run(notifications.tick(cfg))
        prefs = {"channel": "portal", "ball": False, "decisions": False, "documents": True}
        saved = client.put("/api/notifications/prefs", headers=FOREMAN, json=prefs).json()
        assert saved["prefs"]["ball"] is True and saved["prefs"]["decisions"] is False
        _issue(client, GIP, ball="role:foreman")
        asyncio.run(notifications.tick(cfg))
        items = client.get("/api/notifications", headers=FOREMAN).json()["items"]
        assert any(n["kind"] == "ball" for n in items)


def test_the_move_goes_only_to_a_party_a_person_answers_for(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    with client:
        parties = {p["key"] for p in client.get("/api/issues/parties", headers=GIP).json()}
        assert {"role:gip", "role:foreman", "role:guest"} <= parties
        # No team member leads «Электрика» yet: it is not offered and a move there is refused.
        assert "domain:D02_Electrical_Automation" not in parties
        refused = client.post(
            "/api/issues",
            headers=GIP,
            data={"title": "Щит", "ball": "domain:D02_Electrical_Automation"},
        )
        assert refused.status_code == 409
        assert "никто не отвечает" in refused.json()["detail"]
        issue = _issue(client, GIP)
        moved = client.patch(
            f"/api/issues/{issue['id']}",
            headers=GIP,
            json={"ball": "domain:D02_Electrical_Automation"},
        )
        assert moved.status_code == 409

        # Once a person leads the section, the move may go there.
        _electrician(client)
        parties = {p["key"] for p in client.get("/api/issues/parties", headers=GIP).json()}
        assert "domain:D02_Electrical_Automation" in parties


def test_admission_time_and_rework_with_its_reason(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    with client:
        res = client.post(
            "/api/tasks",
            headers=GIP,
            json={
                "title": "Электрика: щит и линии",
                "domain": "D02_Electrical_Automation",
                "stage": "project",
                "assignee": "role:foreman",
                "checks": ["result_files"],
            },
        )
        assert res.status_code == 200, res.text
        tid = res.json()["id"]
        assert client.post(f"/api/tasks/{tid}/inputs/confirm", headers=FOREMAN).status_code == 200

        def hand_in(note: str) -> None:
            r = client.post(
                f"/api/tasks/{tid}/results",
                headers=FOREMAN,
                data={"note": note, "made_by": "Бахтиёр Каримов"},
                files=[("files", ("plan.pdf", b"%PDF-1.4\n", "application/pdf"))],
            )
            assert r.json()["state"] == "approval", r.text

        hand_in("v1")
        returned = client.post(
            f"/api/tasks/{tid}/return", headers=GIP, data={"note": "Нет щита в ведомости"}
        )
        assert returned.status_code == 200, returned.text
        row = next(t for t in client.get("/api/tasks", headers=GIP).json() if t["id"] == tid)
        assert row["rework_note"] == "Нет щита в ведомости"

        hand_in("v2")
        approved = client.post(f"/api/tasks/{tid}/approve", headers=GIP, data={"version": 2})
        assert approved.status_code == 200, approved.text
        row = next(t for t in client.get("/api/tasks", headers=GIP).json() if t["id"] == tid)
        assert row["rework_note"] == ""

        m = client.get("/api/tasks/metrics?stage=project", headers=GIP).json()
        assert m["decided"] == 2 and m["results"] == 2 and m["reworked"] == 1
        assert m["admission_avg_hours"] is not None and m["admission_avg_hours"] >= 0
        assert m["reworks"] == [
            {
                "task_id": tid,
                "title": "Электрика: щит и линии",
                "version": 1,
                "reason": "Нет щита в ведомости",
            }
        ]
