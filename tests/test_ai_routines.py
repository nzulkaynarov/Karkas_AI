"""Standing instructions of the ИИ-ГИП (plan package 2.11).

One run per event, never two; switching on does not replay history; what a routine prepares
waits for the approver the object template names, unless it changes nothing.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import ai_desk, ai_routines, pascal_house, task_store
from karkas_ai.services.llm_gateway import LlmGateway
from karkas_ai.services.object_template import load_template
from tests.test_ai_desk import FOREMAN, GIP, FakeModel, _object
from tests.test_ai_desk import model as model  # noqa: F401 - the fixture


class _Hooks:
    def __init__(self, cfg: Settings) -> None:
        self.started: list[int] = []
        self.photos: list[str] = []
        self.hooks = ai_routines.Hooks(
            start_ai=self.started.append,
            photo=self._photo,
            gateway=LlmGateway(cfg),
            cfg=cfg,
        )

    def _photo(self, view_id: str) -> str:
        self.photos.append(view_id)
        return f"job-{len(self.photos)}"


def _ctx(cfg: Settings) -> task_store.TaskContext:
    return task_store.TaskContext(
        wip_dir=cfg.wip_dir,
        master_context_dir=cfg.master_context_dir,
        base_geometry_dir=cfg.base_geometry_dir,
        deliverables_dir=cfg.deliverables_dir,
        template=load_template(cfg.object_template_path),
    )


def _tick(cfg: Settings, h: _Hooks, now: datetime | None = None) -> None:
    asyncio.run(ai_routines.tick(_ctx(cfg), h.hooks, now))


def _task(client: TestClient, **over: Any) -> dict[str, Any]:
    body = {
        "title": "Электрика: щит и линии",
        "domain": "D02_Electrical_Automation",
        "stage": "project",
        "assignee": "role:foreman",
        "checks": ["result_files"],
        **over,
    }
    res = client.post("/api/tasks", headers=GIP, json=body)
    assert res.status_code == 200, res.text
    return res.json()


def _routine(client: TestClient, key: str) -> dict[str, Any]:
    view = client.get("/api/ai/routines", headers=GIP).json()
    return next(i for i in view["items"] if i["key"] == key)


def test_a_question_gets_one_draft_answer_that_reaches_the_asker_once_approved(
    tmp_path: Path, model: FakeModel
) -> None:
    cfg = _object(tmp_path)
    h = _Hooks(cfg)
    with TestClient(create_app(cfg)) as client:
        _tick(cfg, h)  # the switches take the template's default from now
        task = _task(client)
        # The approver speaking is not a question for the ИИ-ГИП.
        client.post(
            f"/api/tasks/{task['id']}/comments", headers=GIP, data={"body": "Срок — пятница"}
        )
        client.post(
            f"/api/tasks/{task['id']}/comments",
            headers=FOREMAN,
            data={"body": "Какое сечение кабеля на кухню?"},
        )
        _tick(cfg, h)
        _tick(cfg, h)
        assert len(h.started) == 1
        answer_id = h.started[0]
        draft = client.get(f"/api/tasks/{answer_id}", headers=GIP).json()
        assert draft["assignee"]["key"] == "ai:gip"
        assert draft["approver"]["key"] == "role:gip"  # who approves the assignment asked on
        assert "Какое сечение кабеля на кухню?" in draft["brief"]

        asyncio.run(ai_desk.run(_ctx(cfg), cfg, h.hooks.gateway, answer_id))
        assert model.calls[-1]["class"] == "reference"  # a reference lookup: the local model
        asked = client.get(f"/api/tasks/{task['id']}", headers=GIP).json()
        assert not any(e["author_name"] == "ИИ-ГИП" for e in asked["events"])
        approved = client.post(
            f"/api/tasks/{answer_id}/approve", headers=GIP, data={"version": "1"}
        ).json()
        assert approved["state"] == "approved"
        asked = client.get(f"/api/tasks/{task['id']}", headers=GIP).json()
        reply = [e for e in asked["events"] if e["author_name"] == "ИИ-ГИП"]
        # The number is the model's call count: after 18:00 the summary of the day calls it too.
        assert len(reply) == 1 and reply[0]["body"].startswith("Ответ №")

        row = _routine(client, "answer")
        assert row["runs"] == 1 and row["decided"] == 1 and row["returned_pct"] == 0


def test_a_design_assignment_gets_a_draft_layout_and_draft_views_once_per_model(
    tmp_path: Path, model: FakeModel
) -> None:
    cfg = _object(tmp_path)
    h = _Hooks(cfg)
    record = tmp_path / pascal_house.RECORD
    record.parent.mkdir(parents=True)
    built = datetime.now(UTC) + timedelta(seconds=1)
    record.write_text(json.dumps({"built_at": built.isoformat()}), "utf-8")
    views = ["street-s", "room-a", "room-b"]
    ai_routines_view_ids = ai_routines._view_ids
    ai_routines._view_ids = lambda hooks: views  # type: ignore[assignment]
    try:
        with TestClient(create_app(cfg)) as client:
            _tick(cfg, h)
            design = _task(
                client,
                title="Дизайн и визуализация",
                domain="design",
                assignee="domain:design",
                checks=["result_files", "room_views"],
            )
            _tick(cfg, h)
            _tick(cfg, h)
            assert len(h.started) == 1
            layout = client.get(f"/api/tasks/{h.started[0]}", headers=GIP).json()
            assert layout["approver"]["key"] == "domain:design"
            assert layout["title"] == "Черновая расстановка: «Дизайн и визуализация»"
            assert h.photos == views  # once for this model

            # The house rebuilt: new draft views, once.
            later = built + timedelta(hours=1)
            record.write_text(json.dumps({"built_at": later.isoformat()}), "utf-8")
            _tick(cfg, h)
            _tick(cfg, h)
            assert h.photos == views * 2

            # The design assignment approved: no more draft views.
            assert design["id"]
            row = _routine(client, "views_draft")
            assert row["runs"] == 2 and row["auto"] is True and row["returned_pct"] is None
    finally:
        ai_routines._view_ids = ai_routines_view_ids  # type: ignore[assignment]


def test_switched_off_it_does_nothing_and_switched_on_it_does_not_replay(
    tmp_path: Path, model: FakeModel
) -> None:
    cfg = _object(tmp_path)
    h = _Hooks(cfg)
    with TestClient(create_app(cfg)) as client:
        _tick(cfg, h)
        assert (
            client.put("/api/ai/routines/answer", headers=FOREMAN, json={"enabled": False})
        ).status_code == 403
        off = client.put("/api/ai/routines/answer", headers=GIP, json={"enabled": False}).json()
        assert next(i for i in off["items"] if i["key"] == "answer")["enabled"] is False
        task = _task(client)
        client.post(f"/api/tasks/{task['id']}/comments", headers=FOREMAN, data={"body": "Где щит?"})
        _tick(cfg, h)
        assert h.started == []
        client.put("/api/ai/routines/answer", headers=GIP, json={"enabled": True})
        _tick(cfg, h)
        assert h.started == []  # the question asked while it was off is not replayed
        client.post(
            f"/api/tasks/{task['id']}/comments", headers=FOREMAN, data={"body": "А автомат?"}
        )
        _tick(cfg, h)
        assert len(h.started) == 1
        listed = client.get("/api/ai/routines", headers=FOREMAN)
        assert listed.status_code == 200
        # Stages as a list with their names in the same order; none means every stage (К9).
        by_key = {r["key"]: r for r in listed.json()["items"]}
        assert by_key["layout_draft"]["stages"] == ["concept", "project"]
        assert by_key["layout_draft"]["stage_names"] == ["Концепция", "Проект"]
        assert (
            by_key["answer"]["stages"] == [] and by_key["answer"]["stage_label"] == "Любая стадия"
        )


def test_the_summary_of_the_day_is_written_once_after_its_hour_and_waits_out_a_gateway_failure(
    tmp_path: Path, model: FakeModel
) -> None:
    cfg = _object(tmp_path)
    h = _Hooks(cfg)
    with TestClient(create_app(cfg)) as client:
        _task(client)
        local = datetime.now().astimezone()
        morning = local.replace(hour=9, minute=0)
        evening = local.replace(hour=18, minute=5)
        _tick(cfg, h, morning)
        assert client.get("/api/ai/routines", headers=GIP).json()["digest"] is None

        model.fail = True
        _tick(cfg, h, evening)
        digest = client.get("/api/ai/routines", headers=GIP).json()["digest"]
        assert digest["text"] == "" and "недоступен" in digest["wait"]
        _tick(cfg, h, evening + timedelta(minutes=5))  # too soon to try again
        assert len(model.calls) == 1

        model.fail = False
        _tick(cfg, h, evening + timedelta(minutes=20))
        _tick(cfg, h, evening + timedelta(minutes=40))
        assert len(model.calls) == 2
        digest = client.get("/api/ai/routines", headers=GIP).json()["digest"]
        assert digest["text"].startswith("Ответ №2") and digest["wait"] == ""
        facts = model.calls[-1]["messages"][1]["content"]
        assert "Электрика: щит и линии" in facts
        assert model.calls[-1]["class"] == "fast"
        assert _routine(client, "daily_summary")["auto"] is True
