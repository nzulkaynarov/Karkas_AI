"""Instructions to the ИИ-ГИП (plan package 2.10): an assignment like any other.

The model is replaced by a fake that records what it was asked; the gateway, its limits and
tracing are covered in ``test_llm_gateway.py``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.models import PassportData
from karkas_ai.services import ai_desk, ai_prompt
from karkas_ai.services.auth import required_role
from karkas_ai.services.llm_gateway import LlmGateway, LlmResult, LlmUnavailable, Route

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
TOKENS = f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Прораб Бахтиёр:{FOREMAN_TOKEN}"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}


class FakeModel:
    """Answers like the gateway would; ``fail`` makes the gateway unavailable."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = False
        self.cut_off = False

    async def complete(
        self, gateway: LlmGateway, model_class: str, messages: list[dict[str, str]], **kw: Any
    ) -> LlmResult:
        self.calls.append({"class": model_class, "messages": messages, **kw})
        if self.fail:
            raise LlmUnavailable("Шлюз моделей недоступен.")
        route = Route(model_class, "luna-smart", "openai/luna-smart", "", None, True, False)  # type: ignore[arg-type]
        return LlmResult(
            text=f"Ответ №{len(self.calls)}: два задания стадии ещё не утверждены.",
            route=route,
            latency_ms=5,
            trace_id=f"trace-{len(self.calls)}",
            cut_off=self.cut_off,
        )


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    fake = FakeModel()

    async def complete(self: LlmGateway, model_class: str, messages: list, **kw: Any) -> Any:
        return await fake.complete(self, model_class, messages, **kw)

    monkeypatch.setattr(LlmGateway, "complete", complete)
    return fake


def _object(tmp_path: Path) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        "# Паспорт\n\n- **Object Name:** Дом у реки\n", "utf-8"
    )
    (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("house v1", "utf-8")
    for pkg in (
        "PKG_01_Electrical",
        "PKG_02_MEP_HVAC",
        "PKG_03_Fabrication",
        "PKG_04_General_Works",
    ):
        (tmp_path / "03_DELIVERABLES" / pkg).mkdir(parents=True)
        (tmp_path / "03_DELIVERABLES" / pkg / "package_meta.json").write_text(
            json.dumps({"current_version": "v1.4"}), "utf-8"
        )
    return Settings(
        repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False, object_template=TEMPLATE
    )


def _object_state(root: Path) -> dict[str, str]:
    """Every file of the object outside the assignments' own result folders."""
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "tasks" not in p.relative_to(root).parts
    }


def _wait_done(client: TestClient, task_id: int, headers: dict[str, str]) -> dict[str, Any]:
    """Wait for the run to end (the service signals it), then read the assignment once."""
    assert ai_desk.wait_until_done(task_id, timeout_s=30), "the ИИ-ГИП did not finish"
    task: dict[str, Any] = client.get(f"/api/tasks/{task_id}", headers=headers).json()
    assert not task["ai_working"]
    return task


def test_instruction_is_an_assignment_and_changes_nothing_until_approved(
    tmp_path: Path, model: FakeModel
) -> None:
    cfg = _object(tmp_path)
    before = _object_state(tmp_path)
    with TestClient(create_app(cfg)) as client:
        made = client.post(
            "/api/ai/assignments",
            json={"text": "Что мешает перейти к согласованию?"},
            headers=GIP,
        )
        assert made.status_code == 200, made.text
        task_id = made.json()["id"]
        task = _wait_done(client, task_id, GIP)

        # Six steps: inputs confirmed by the ИИ-ГИП, a version handed in, checked, waiting.
        assert task["assignee"]["label"] == "ИИ-ГИП"
        assert task["approver"]["key"] == "role:gip"
        assert task["state"] == "approval" and task["my_turn"] is True
        assert task["inputs_confirmed_by"] == "ИИ-ГИП"
        result = task["results"][0]
        assert result["made_by"] == "ИИ-ГИП" and result["how"] == "Подготовил ИИ-ГИП"
        assert all(c["ok"] for c in result["checks"])
        answer = client.get(result["files"][0]["url"], headers=GIP).text
        assert "## Исходные" in answer and "Паспорт объекта: версия" in answer

        # The model got the object from its passport, not from code; work goes to «work».
        call = model.calls[0]
        assert call["class"] == "work" and call["task"] == "ai-assignment"
        assert "«Дом у реки»" in call["messages"][0]["content"]
        assert "не указано в паспорте" in call["messages"][0]["content"]
        assert call["metadata"]["instructed_by"] == "Алишер Юсупов"

        # Nothing in the object's data changed, and approving only files the answer.
        assert _object_state(tmp_path) == before
        ok = client.post(f"/api/tasks/{task_id}/approve", data={"version": 1}, headers=GIP)
        assert ok.status_code == 200 and ok.json()["state"] == "approved"
        assert _object_state(tmp_path) == before
        documents = client.get("/api/tasks/results", headers=GIP).json()
        assert documents[0]["made_by"] == "ИИ-ГИП"
        assert documents[0]["approved_by"] == "Алишер Юсупов"

        desk = client.get("/api/ai/desk", headers=GIP).json()
        assert desk["done_week"] == 1 and desk["waiting"] == []
        assert desk["done"][0]["decision"] == "approved"


def test_kind_of_instruction_comes_from_the_template_and_returns_are_counted(
    tmp_path: Path, model: FakeModel
) -> None:
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        desk = client.get("/api/ai/desk", headers=FOREMAN).json()
        quick = {q["title"]: q for q in desk["quick"]}
        assert "Сводка за день" in quick and desk["stage_label"] == "Обращение"

        made = client.post(
            "/api/ai/assignments", json={"key": "cross_check"}, headers=FOREMAN
        ).json()
        task = _wait_done(client, made["id"], FOREMAN)
        assert model.calls[0]["class"] == "heavy"
        # Whoever instructs approves: the foreman here, not the ГИП.
        assert task["approver"]["key"] == "role:foreman"
        assert (
            client.post(
                f"/api/tasks/{task['id']}/approve", data={"version": 1}, headers=GIP
            ).status_code
            == 403
        )

        back = client.post(
            f"/api/tasks/{task['id']}/return",
            data={"note": "Добавь стык кухни и розеток"},
            headers=FOREMAN,
        )
        assert back.status_code == 200
        task = _wait_done(client, task["id"], FOREMAN)
        # The ИИ-ГИП took the remark and handed in v2 by itself.
        assert task["latest_version"] == 2 and task["state"] == "approval", (
            task["state"],
            task["latest_version"],
            task.get("waiting_reason"),
            [c["class"] for c in model.calls],
        )
        assert "Добавь стык кухни и розеток" in model.calls[1]["messages"][1]["content"]

        desk = client.get("/api/ai/desk", headers=FOREMAN).json()
        heavy = next(c for c in desk["classes"] if c["ai_class"] == "heavy")
        assert heavy == {
            "ai_class": "heavy",
            "label": "Большая работа",
            "decided": 1,
            "returned": 1,
        }
        assert [w["id"] for w in desk["waiting"]] == [task["id"]]
        assert desk["waiting"][0]["my_turn"] is True


def test_unavailable_gateway_leaves_the_instruction_waiting(
    tmp_path: Path, model: FakeModel
) -> None:
    model.fail = True
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        made = client.post(
            "/api/ai/assignments", json={"text": "Сводка за день"}, headers=GIP
        ).json()
        task = _wait_done(client, made["id"], GIP)
        assert task["state"] == "work" and task["results"] == []
        assert task["events"][-1]["kind"] == "ai_waiting"
        assert "Шлюз моделей недоступен" in task["events"][-1]["body"]
        desk = client.get("/api/ai/desk", headers=GIP).json()
        assert "Шлюз моделей недоступен" in desk["working"][0]["waiting_reason"]

        model.fail = False
        again = client.post(f"/api/ai/assignments/{task['id']}/retry", headers=GIP)
        assert again.status_code == 200
        assert _wait_done(client, task["id"], GIP)["state"] == "approval"


def test_access_and_prompt_rules() -> None:
    assert required_role("GET", "/api/ai/desk") == "foreman"
    assert required_role("POST", "/api/ai/assignments") == "foreman"
    assert required_role("POST", "/api/tasks/5/approve") == "foreman"

    template = ai_prompt.TEMPLATE_PATH.read_text(encoding="utf-8")
    # No object is named in the prompt's text: its facts come from the passport.
    for word in ("KRK-", "Янгибазар", "Старый дом", "28 кВт"):
        assert word not in template
    text = ai_prompt.compile_prompt(
        template, PassportData(object_name="Дом у реки", project_code="KRK-009", standards="[TBD]")
    )
    assert "«Дом у реки» (KRK-009)" in text and "Нормы объекта: не указано в паспорте" in text
    assert "{{" not in text


def test_an_answer_cut_off_by_the_limit_is_not_handed_in(tmp_path: Path, model: FakeModel) -> None:
    model.cut_off = True
    with TestClient(create_app(_object(tmp_path))) as client:
        given = client.post("/api/ai/assignments", headers=GIP, json={"text": "Сверь комнаты"})
        assert given.status_code == 200, given.text
        task = _wait_done(client, given.json()["id"], GIP)
        assert task["results"] == [] and "оборван" in task["events"][-1]["body"]

        model.cut_off = False
        client.post(f"/api/ai/assignments/{task['id']}/retry", headers=GIP)
        task = _wait_done(client, task["id"], GIP)
        assert task["state"] == "approval" and len(task["results"]) == 1


def test_the_returned_files_and_the_latest_release_are_inputs_of_an_instruction(
    tmp_path: Path, model: FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    from karkas_ai.services import release, section_return

    cfg = _object(tmp_path)
    folder = tmp_path / section_return.RETURNS / "3"
    folder.mkdir(parents=True)
    said = {"changed": ["№ 17 Розетка, Кухня: от угла 400 → 900"], "clashes": ["№ 17: у мойки"]}
    record = {
        "number": 3, "section": "electrics", "by": "Электрик", "at": "2026-12-20T09:00:00+00:00",
        "files": ["ЭО_точки.xlsx"], "difference": said, "applied": None,
    }  # fmt: skip
    section_return._save(folder, record)
    with TestClient(create_app(cfg)) as client:
        quick = {q["key"] for q in client.get("/api/ai/desk", headers=GIP).json()["quick"]}
        assert {"return_check", "release_diff", "album_text"} <= quick

        made = client.post("/api/ai/assignments", json={"key": "return_check"}, headers=GIP)
        task = _wait_done(client, made.json()["id"], GIP)
        waits = next(i for i in task["inputs"] if i["kind"] == "returns")
        assert waits["version"] == "№ 3" and task["state"] == "approval"
        asked = model.calls[0]["messages"][1]["content"]
        assert "Возврат № 3, раздел «Электрика», вернул Электрик" in asked
        assert "№ 17 Розетка, Кухня: от угла 400 → 900" in asked and "№ 17: у мойки" in asked
        assert "правка приносит новые пересечения" in asked and "на своей стене" in asked

        # the difference of releases waits for the first release, then is told from its files
        made = client.post("/api/ai/assignments", json={"key": "release_diff"}, headers=GIP)
        task = _wait_done(client, made.json()["id"], GIP)
        assert task["state"] != "approval" and len(model.calls) == 1
        two = [
            {"number": 2, "by": "ГИП", "note": "После правок", "clashes": ["№ 17: у мойки"],
             "packages": {"PKG_01_Electrical": "v1.8"}},
            {"number": 1, "by": "ГИП", "note": "", "clashes": [], "packages": {}},
        ]  # fmt: skip
        line = {
            "package": "PKG_01_Electrical",
            "name": "Розетка",
            "was": 17,
            "now": 18,
            "money": 12,
        }
        files = [{"path": "03_DELIVERABLES/PKG_01_Electrical/04_BOM_Spec.xlsx"}]
        monkeypatch.setattr(release, "listing", lambda root: two)
        monkeypatch.setattr(
            release, "shown", lambda root: {"total_usd": 46622.55, "contingency_pct": 15}
        )
        monkeypatch.setattr(
            release, "compare", lambda root, a, b: {"files": files, "lines": [line], "money": 12}
        )
        made = client.post("/api/ai/assignments", json={"key": "release_diff"}, headers=GIP)
        task = _wait_done(client, made.json()["id"], GIP)
        assert task["state"] == "approval"
        assert next(i for i in task["inputs"] if i["kind"] == "release")["version"] == "выпуск 2"
        # given a second time, the instruction is a new assignment; the earlier one is kept
        keys = [t["template_key"] for t in client.get("/api/tasks", headers=GIP).json()]
        assert keys.count("ai:release_diff") == 1 and f"ai:release_diff#{task['id'] - 1}" in keys
        asked = model.calls[-1]["messages"][1]["content"]
        assert "Выпуск 2, допустил ГИП, зачем: После правок" in asked
        assert "Электрика: Розетка — 17 → 18, +12 USD" in asked and "04_BOM_Spec.xlsx" in asked
        assert "Смета выпуска: 46623 USD с запасом 15 %" in asked
