"""The ИИ-ГИП under the reference process (plan package 3.8).

It prepares and proposes; a person admits and an outside party signs. No instruction moves
a result to «Допущено» or «Подписано» by itself; the stage report it drafts enters the gate
package only once a person admitted it, marked as the ИИ-ГИП's draft. Standing instructions
work on their stages; the summary of the day starts from what the gates miss.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from karkas_ai.app import create_app
from karkas_ai.db import transaction
from karkas_ai.db.schema import signatures
from karkas_ai.services import ai_desk, ai_prompt, ai_routines, task_store
from karkas_ai.services.object_template import load_template
from tests.test_ai_desk import GIP, TEMPLATE, FakeModel, _object, _wait_done, model  # noqa: F401


def test_no_instruction_admits_or_signs(tmp_path: Path, model: FakeModel) -> None:  # noqa: F811
    cfg = _object(tmp_path)
    template = load_template(TEMPLATE)
    with TestClient(create_app(cfg)) as client:
        for item in template.ai_instructions:
            made = client.post("/api/ai/assignments", json={"key": item.key}, headers=GIP)
            assert made.status_code == 200, (item.key, made.text)
            task = _wait_done(client, made.json()["id"], GIP)
            # Handed in and waiting for a person: never admitted or signed by the ИИ-ГИП.
            # (What is told from a release waits for the first release.)
            # (A draft of a section waits for the plan of the house and the section's table.)
            about_release = any(i["kind"] == "release" for i in item.inputs)
            waits = "inputs" if about_release else "work" if item.draft else "approval"
            assert task["state"] == waits, item.key
            assert task["signed_by"] == "none" and task["can_sign"] is False
            assert task["template_key"] == f"ai:{item.key}"
        ctx = task_store.TaskContext(
            wip_dir=cfg.wip_dir,
            master_context_dir=cfg.master_context_dir,
            base_geometry_dir=cfg.base_geometry_dir,
            deliverables_dir=cfg.deliverables_dir,
            template=template,
        )
        some = next(
            t["id"]
            for t in client.get("/api/tasks", headers=GIP).json()
            if t["state"] == "approval"
        )
        with pytest.raises(task_store.TaskForbiddenError):
            task_store.approve(ctx, some, ai_desk.AI_PRINCIPAL, 1)
        with transaction() as conn:
            assert conn.execute(select(signatures)).first() is None

    # Its prompt says so and knows the stages from the template.
    text = asyncio.run(ai_prompt.system_prompt(cfg)).text
    assert "Ты не допускаешь и не подписываешь" in text
    assert "- 0. Обращение:" in text and "- 7. Гарантия:" in text
    assert "{{" not in text


def test_the_stage_report_enters_the_package_only_once_admitted(
    tmp_path: Path,
    model: FakeModel,  # noqa: F811
) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        made = client.post("/api/ai/assignments", json={"key": "stage_report"}, headers=GIP)
        task = _wait_done(client, made.json()["id"], GIP)
        assert task["stage"] == "intake"
        # The model was told what the gates of the stage miss.
        assert "До ворот стадии «Обращение»" in model.calls[0]["messages"][1]["content"]

        def report_parts() -> list[dict]:
            view = client.get("/api/object/gates/intake", headers=GIP).json()
            return [p for p in view["parts"] if p["key"].startswith("report:")]

        assert report_parts() == [], "a draft nobody admitted is not in the package"
        ok = client.post(f"/api/tasks/{task['id']}/approve", data={"version": 1}, headers=GIP)
        assert ok.status_code == 200, ok.text
        [part] = report_parts()
        assert part["label"] == "Отчёт об увязке разделов" and part["ai_draft"] is True
        assert "допустил Алишер Юсупов" in part["detail"] and part["ready"] is True
        assert part["files"], "the reviewer can open it"


def test_standing_instructions_work_on_their_stages_and_the_summary_names_the_gates(
    tmp_path: Path,
) -> None:
    template = load_template(TEMPLATE)
    impact = template.ai_routine("impact")
    assert impact is not None
    assert impact.stages == ("concept", "project", "documents", "build")
    assert impact.works_on("project") and not impact.works_on("intake")
    daily = template.ai_routine("daily_summary")
    assert daily is not None and daily.works_on("warranty")

    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)):
        ctx = task_store.TaskContext(
            wip_dir=cfg.wip_dir,
            master_context_dir=cfg.master_context_dir,
            base_geometry_dir=cfg.base_geometry_dir,
            deliverables_dir=cfg.deliverables_dir,
            template=template,
        )
        facts = ai_routines.day_facts(ctx, cfg, datetime.now(UTC))
        assert facts.startswith("## До ворот стадии «Обращение» не хватает\n- ")


def test_a_routine_stage_must_exist(tmp_path: Path) -> None:
    data = json.loads(TEMPLATE.read_text("utf-8"))
    data["ai_routines"][0]["stages"] = ["project", "nowhere"]
    bad = tmp_path / "t.json"
    bad.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    with pytest.raises(Exception, match="unknown stage"):
        load_template(bad)


def test_a_routine_names_its_stages_in_one_form(tmp_path: Path) -> None:
    """Plan К9: `stages` is a list (none for every stage); the former `stage` is refused."""
    data = json.loads(TEMPLATE.read_text("utf-8"))
    data["ai_routines"][0]["stage"] = "project"
    bad = tmp_path / "t.json"
    bad.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    with pytest.raises(Exception, match="as a list"):
        load_template(bad)
