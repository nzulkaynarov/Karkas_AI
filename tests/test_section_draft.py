"""A draft of a section made by the ИИ-ГИП: edits of the table of points, taken as a return."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.services import section_draft, section_files, section_return
from karkas_ai.services.base_plan import PLAN
from karkas_ai.services.llm_gateway import LlmGateway, LlmResult, Route
from karkas_ai.services.sections import ELECTRICS
from tests.test_ai_desk import GIP, _object, _wait_done
from tests.test_clashes import WIRES, _repo

HEAD = "номер;помещение;прибор;где;вдоль;поперёк;высота;линия;клавиша;длина;поворот;примечание"
KEPT = [WIRES[0], WIRES[1], WIRES[3], WIRES[4]]  # at the drain, by the sink, behind the radiator


def _rows(*rows: str) -> list[dict[str, str]]:
    """Rows as the ИИ-ГИП names them: only the cells it gives."""
    names = HEAD.split(";")
    return [{c: v for c, v in zip(names, row.split(";"), strict=True) if v} for row in rows]


def _house(root: Path) -> Path:
    _repo(root)
    (root / ELECTRICS.table).write_text(section_files.rows_csv(KEPT), encoding="utf-8")
    return root


def test_the_walls_where_the_parts_meet_are_told_with_what_stands_on_them(tmp_path: Path) -> None:
    told = section_draft.walls(_house(tmp_path), ELECTRICS)
    assert "### Гостиная-столовая, стена «юг», длина 4000" in told
    assert "- № 4 Розетка, мест 2 (socket_2): вдоль 2100, высота 300" in told
    assert "занимает вдоль 1500–2500, закрывает стену по высоте 0–700" in told
    assert "### Кухня, стена «юг»" in told and "- окно вдоль" in told
    assert told.count("- № 4 Розетка, мест 2, Гостиная-столовая: закрыт прибором") == 1


def test_a_draft_is_kept_as_a_return_and_the_table_stays(tmp_path: Path) -> None:
    repo = _house(tmp_path)
    before = (repo / ELECTRICS.table).read_text(encoding="utf-8")
    trial = section_draft.try_rows(
        repo, ELECTRICS, _rows("4;;;;2700;;;;;;;"), words="Сдвигаю розетку из-за радиатора."
    )
    assert trial.words == "Сдвигаю розетку из-за радиатора." and trial.faults == []
    record = section_draft.keep(repo, ELECTRICS, trial, 7)
    assert record["by"] == "ИИ-ГИП (черновик, поручение № 7)"
    # a cell left empty stays as the table has it: the device, the wall, the height
    assert record["difference"]["changed"] == [
        "№ 4 Розетка, мест 2, Гостиная-столовая: вдоль 2100 → 2700"
    ]
    assert (repo / ELECTRICS.table).read_text(encoding="utf-8") == before
    said = section_draft.outcome(repo, ELECTRICS, record)
    assert "Черновик принят как возврат № 1 и ждёт решения ГИП" in said
    assert "Пересечений раздела сейчас 6; с этой правкой уйдёт 1, останется 5." in said
    # the next draft of the same assignment takes the place of the one nobody decided on
    again = section_draft.try_rows(repo, ELECTRICS, _rows("4;;;;2700;;;;;;;", "2;;;;3500;;;;;;;"))
    assert section_draft.keep(repo, ELECTRICS, again, 7)["number"] == 2
    first, second = (section_return.load(repo, n) for n in (1, 2))
    assert first["dismissed"]["by"] == "ИИ-ГИП: есть новый черновик"
    assert not second.get("dismissed") and len(second["difference"]["changed"]) == 2


def test_what_code_cannot_take_is_named(tmp_path: Path) -> None:
    repo = _house(tmp_path)
    with pytest.raises(section_draft.SectionDraftError, match="Точки № 99 в таблице нет"):
        section_draft.try_rows(repo, ELECTRICS, _rows("99;;;;2700;;;;;;;"))
    with pytest.raises(section_draft.SectionDraftError, match="попадает в проём"):
        section_draft.try_rows(repo, ELECTRICS, _rows("1;;;;1500;;1000;;;;;"))
    # an edit that only trades one clash for another is taken, and named for a second try
    trial = section_draft.try_rows(repo, ELECTRICS, _rows("2;;;;3500;;;;;;;"))
    assert trial.faults == [
        "Правка приносит новое пересечение: № 2 Розетка, мест 2, Кухня: 200 мм от прибора "
        "«Раковина» (№ 1); ближе 600 мм ставят с защитой от брызг"
    ]
    # the same socket by the same sink still stands: nothing went away
    assert trial.says["cleared"] == []
    assert not (repo / section_return.RETURNS).exists()


def _edit(*rows: str, keep: bool = True) -> dict[str, Any]:
    return {"section": "electrics", "rows": _rows(*rows), "keep": keep, "why": "Из-за радиатора."}


class _Model:
    """Answers in turn: a dict is an edit it asks the portal to try, a string its last word."""

    def __init__(self, *answers: str | dict[str, Any]) -> None:
        self.answers, self.calls = list(answers), []  # type: ignore[var-annotated]

    async def complete(self, model_class: str, messages: list[dict[str, Any]]) -> LlmResult:
        self.calls.append(list(messages))
        route = Route(model_class, "luna-pro", "openai/luna-pro", "", None, True, False)  # type: ignore[arg-type]
        said = self.answers[min(len(self.calls), len(self.answers)) - 1]
        if isinstance(said, str):
            return LlmResult(text=said, route=route, latency_ms=5, trace_id="t", cut_off=False)
        call = {"id": f"c{len(self.calls)}", "name": "edit", "arguments": json.dumps(said)}
        return LlmResult(
            text="", route=route, latency_ms=5, trace_id="t", cut_off=False, tool_calls=[call]
        )


def _desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, model: _Model) -> TestClient:
    async def complete(self: LlmGateway, model_class: str, messages: list, **kw: Any) -> Any:
        return await model.complete(model_class, messages)

    monkeypatch.setattr(LlmGateway, "complete", complete)
    cfg = _object(tmp_path)
    _house(tmp_path)
    return TestClient(create_app(cfg))


def test_the_instruction_hands_in_the_draft_after_a_second_try(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _Model(
        _edit("99;;;;2700;;;;;;;"),  # a point the table lacks: the portal says so
        _edit("4;;;;2700;;;;;;;"),
        "Сдвигаю розетку из-за радиатора.",
        _edit("4;;;;2900;;;;;;;"),
        "Сдвигаю дальше, как просили.",
    )
    table = tmp_path / ELECTRICS.table
    with _desk(monkeypatch, tmp_path, model) as client:
        before = table.read_text(encoding="utf-8")
        made = client.post("/api/ai/assignments", json={"key": "draft_electrics"}, headers=GIP)
        assert made.status_code == 200, made.text
        task = _wait_done(client, made.json()["id"], GIP)
        assert task["state"] == "approval", task["events"][-1]
        asked = model.calls[0][1]["content"]
        assert "edit с keep: true" in asked and "## Стены, где есть пересечения" in asked
        assert "Не получилось: Точки № 99 в таблице нет" in model.calls[1][-1]["content"]
        assert "Сохранено как возврат № 1" in model.calls[2][-1]["content"]
        result = task["results"][0]
        names = [f["name"] for f in result["files"]]
        assert names[0] == "answer.md" and re.fullmatch(
            r"ЭО_точки_черновик_[0-9a-f]{8}\.csv", names[1]
        )
        assert all(c["ok"] for c in result["checks"])
        assert "```" not in result["note"]
        assert "Черновик принят как возврат № 1 и ждёт решения ГИП" in result["note"]
        assert section_return.load(tmp_path, 1)["by"] == (
            f"ИИ-ГИП (черновик, поручение № {task['id']})"
        )
        # the ГИП sees it beside the returns of people, and the table is as it was
        waiting = client.get("/api/start", headers=GIP).json()["decisions"]
        assert [d["number"] for d in waiting] == [1]
        assert table.read_text(encoding="utf-8") == before
        # returned for rework: the next version is a new return, the earlier one gives way
        client.post(f"/api/tasks/{task['id']}/return", data={"note": "Дальше"}, headers=GIP)
        task = _wait_done(client, task["id"], GIP)
        assert "возврат № 2" in task["results"][0]["note"]
        assert section_return.load(tmp_path, 1)["dismissed"]
        assert table.read_text(encoding="utf-8") == before


def test_an_answer_without_usable_edits_is_not_handed_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _Model(_edit("99;;;;2700;;;;;;;"), "Сдвиньте розетку сами.")
    with _desk(monkeypatch, tmp_path, model) as client:
        made = client.post("/api/ai/assignments", json={"key": "draft_electrics"}, headers=GIP)
        task = _wait_done(client, made.json()["id"], GIP)
        assert len(model.calls) == 2 and task["results"] == []
        assert task["events"][-1]["kind"] == "ai_waiting"
        assert "Правки не приняты порталом, черновик не сдан" in str(task["events"][-1])
        assert not (tmp_path / section_return.RETURNS).exists()


def test_nothing_to_change_is_an_answer_and_no_plan_is_a_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _Model("Правок нет: пересечений у раздела не записано.")
    with _desk(monkeypatch, tmp_path, model) as client:
        made = client.post("/api/ai/assignments", json={"key": "draft_electrics"}, headers=GIP)
        task = _wait_done(client, made.json()["id"], GIP)
        assert task["state"] == "approval" and len(model.calls) == 1
        assert [f["name"] for f in task["results"][0]["files"]] == ["answer.md"]
        assert not (tmp_path / section_return.RETURNS).exists()
        # an object whose house has no plan yet: the instruction waits and says why
        (tmp_path / PLAN).unlink()
        made = client.post("/api/ai/assignments", json={"key": "draft_electrics"}, headers=GIP)
        task = _wait_done(client, made.json()["id"], GIP)
        assert task["results"] == [] and len(model.calls) == 1
        assert "Черновик раздела пока не из чего готовить: План дома ещё не собран" in str(
            task["events"][-1]
        )
