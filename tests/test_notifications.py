"""Notifications (plan package 2.14).

One message per event to each person it concerns; each chooses what comes and where to;
Telegram goes through the object's bot to the chat the person bound with a one-time link.
Telegram itself is replaced by a fake that answers like its Bot API.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import notifications

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}


def _object(tmp_path: Path, **over: Any) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт\n", "utf-8")
    return Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Бахтиёр Каримов:{FOREMAN_TOKEN}",
        auth_disabled=False,
        object_template=TEMPLATE,
        **over,
    )


def _tick(cfg: Settings, client: httpx.AsyncClient | None = None) -> None:
    asyncio.run(notifications.tick(cfg, client))


def _mine(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    return client.get("/api/notifications", headers=headers).json()


def _task(client: TestClient) -> dict[str, Any]:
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
    return res.json()


def test_the_move_comes_once_to_whose_it_is_and_the_answer_is_counted(tmp_path: Path) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        _tick(cfg)  # notifications start: what is there now is not news
        task = _task(client)
        _tick(cfg)
        _tick(cfg)
        foreman = _mine(client, FOREMAN)
        assert [(n["kind"], n["title"]) for n in foreman["items"]] == [
            ("ball", "Ход за вами: «Электрика: щит и линии»")
        ]
        assert foreman["unread"] == 1 and foreman["items"][0]["link"] == f"/tasks/{task['id']}"
        assert _mine(client, GIP)["items"] == []

        # The result handed in: the move goes to the approver.
        res = client.post(
            f"/api/tasks/{task['id']}/results",
            headers=FOREMAN,
            files={"files": ("щит.pdf", b"%PDF-1.4 test")},
        )
        assert res.status_code == 200, res.text
        _tick(cfg)
        gip = _mine(client, GIP)
        assert [n["title"] for n in gip["items"]] == ["Ход за вами: «Электрика: щит и линии»"]
        foreman = _mine(client, FOREMAN)
        assert foreman["answered_total"] == 1 and foreman["answered_within_day"] == 1

        # Read: the count drops; reading again changes nothing.
        read = client.post("/api/notifications/read", headers=FOREMAN).json()
        assert read["unread"] == 0 and read["items"][0]["read"] is True
        assert client.post("/api/notifications/read", headers={}).status_code == 401


def test_what_was_switched_off_does_not_come(tmp_path: Path) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        _tick(cfg)
        prefs = {
            "channel": "portal",
            "ball": False,
            "decisions": True,
            "documents": True,
            "digest": False,
        }
        saved = client.put("/api/notifications/prefs", headers=FOREMAN, json=prefs).json()
        # Э4: «the move came to you» cannot be switched off; only its channel is chosen.
        assert saved["prefs"]["ball"] is True
        _task(client)
        _tick(cfg)
        assert [n["kind"] for n in _mine(client, FOREMAN)["items"]] == ["ball"]


def test_a_decision_on_my_issue_comes_to_me(tmp_path: Path) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        _tick(cfg)
        issue = client.post(
            "/api/issues",
            data={
                "title": "Розетка у мойки ближе 600 мм",
                "description": "Сдвинуть",
                "blocks_work": "true",
            },
            headers=FOREMAN,
        ).json()
        _tick(cfg)
        # The new issue is the lead engineer's move.
        assert issue["blocks_work"] is True
        came = _mine(client, GIP)["items"]
        assert [n["kind"] for n in came] == ["ball"]
        assert came[0]["body"].endswith("Мешает продолжать работу")
        decided = client.patch(
            f"/api/issues/{issue['id']}",
            json={"status": "rejected", "note": "Так по норме"},
            headers=GIP,
        )
        assert decided.status_code == 200, decided.text
        _tick(cfg)
        mine = _mine(client, FOREMAN)
        assert [n["title"] for n in mine["items"]] == [f"Замечание № {issue['id']}: отклонено"]


class _Telegram:
    """Answers like the Telegram Bot API: one update with the person's code, then messages."""

    def __init__(self) -> None:
        self.updates: list[dict[str, Any]] = []
        self.sent: list[dict[str, Any]] = []
        self.fail = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.startswith("/bot123:secret/")
        method = request.url.path.rsplit("/", 1)[1]
        if method == "getUpdates":
            offset = int(request.url.params.get("offset", "0"))
            result = [u for u in self.updates if u["update_id"] >= offset]
            return httpx.Response(200, json={"ok": True, "result": result})
        if self.fail:
            return httpx.Response(500, json={"ok": False})
        self.sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {}})


def test_telegram_is_bound_by_a_one_time_link_and_gets_each_message_once(tmp_path: Path) -> None:
    cfg = _object(
        tmp_path,
        telegram_bot_token="123:secret",
        telegram_bot_name="karkas_object_bot",
        telegram_api="https://tg.test",
        portal_url="https://portal.test",
    )
    tg = _Telegram()
    transport = httpx.MockTransport(tg.handler)

    def tick() -> None:
        async def go() -> None:
            async with httpx.AsyncClient(transport=transport) as http:
                await notifications.tick(cfg, http)

        asyncio.run(go())

    with TestClient(create_app(cfg)) as client:
        tick()
        state = _mine(client, FOREMAN)["telegram"]
        assert state == {"available": True, "linked": False}
        link = client.post("/api/notifications/telegram/link", headers=FOREMAN).json()["link"]
        assert link.startswith("https://t.me/karkas_object_bot?start=")
        code = link.rsplit("=", 1)[1]
        tg.updates.append(
            {"update_id": 7, "message": {"text": f"/start {code}", "chat": {"id": 4242}}}
        )
        tick()
        assert tg.sent[-1]["chat_id"] == 4242 and tg.sent[-1]["text"].startswith("Готово")
        view = _mine(client, FOREMAN)
        assert view["telegram"]["linked"] is True and view["prefs"]["channel"] == "telegram"

        task = _task(client)
        tick()
        tick()
        messages = [m for m in tg.sent if m["text"].startswith("Ход за вами")]
        assert len(messages) == 1
        assert messages[0]["text"].endswith(f"https://portal.test/tasks/{task['id']}")
        assert _mine(client, FOREMAN)["items"][0]["sent"] is True

        # Telegram refusing: the message stays in the portal, marked, not sent again and again.
        tg.fail = True
        client.post(
            f"/api/tasks/{task['id']}/results", headers=FOREMAN, files={"files": ("a.pdf", b"%PDF")}
        )
        client.post(f"/api/tasks/{task['id']}/return", headers=GIP, data={"note": "Нет схемы"})
        tick()
        tick()
        item = _mine(client, FOREMAN)["items"][0]
        assert item["sent"] is False and "500" in item["send_error"]

        # A link sent to oneself from a phone (plan Ш3) goes the same way, to this person only.
        tg.fail = False
        sent = client.post(
            "/api/notifications/self",
            headers=FOREMAN,
            json={"link": "/gates/concept", "title": "Отправить пакет стадии"},
        )
        assert sent.status_code == 200
        (mine,) = [i for i in sent.json()["items"] if i["kind"] == "self"]
        assert mine["title"] == "Открыть за компьютером: Отправить пакет стадии"
        assert mine["link"] == "/gates/concept" and mine["read"] is False
        assert not [i for i in _mine(client, GIP)["items"] if i["kind"] == "self"]
        tick()
        assert tg.sent[-1]["text"].endswith("https://portal.test/gates/concept")
        for bad in ("https://elsewhere.test/x", "//elsewhere.test/x"):
            refused = client.post(
                "/api/notifications/self", headers=FOREMAN, json={"link": bad, "title": "x"}
            )
            assert refused.status_code == 400

        off = client.post("/api/notifications/telegram/unlink", headers=FOREMAN).json()
        assert off["telegram"]["linked"] is False and off["prefs"]["channel"] == "portal"


def test_without_a_bot_telegram_cannot_be_linked(tmp_path: Path) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        assert _mine(client, FOREMAN)["telegram"] == {"available": False, "linked": False}
        assert client.post("/api/notifications/telegram/link", headers=FOREMAN).status_code == 409


def test_a_move_nobody_answers_for_goes_to_the_lead_engineer(tmp_path: Path) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        _tick(cfg)
        res = client.post(
            "/api/tasks",
            headers=GIP,
            json={
                "title": "Отопление: петли",
                "domain": "D03_MEP_HVAC_Plumbing",
                "stage": "project",
                "assignee": "domain:D03_MEP_HVAC_Plumbing",
                "checks": ["result_files"],
            },
        )
        assert res.status_code == 200, res.text
        _tick(cfg)
        came = _mine(client, GIP)["items"]
        assert len(came) == 1
        assert came[0]["title"].startswith("Ход у «") and "никто не отвечает" in came[0]["title"]
        assert came[0]["link"] == f"/tasks/{res.json()['id']}"
        assert _mine(client, FOREMAN)["items"] == []
