"""Issues in the new design (plan package 2.12): what a decision would change, and its summary.

«Что изменится» is a trial recalculation by the fabrication calc with the proposed size, and
nothing is written; the ИИ-ГИП's summary is prepared in the background and only explains.
The model is replaced by a fake, as in ``test_ai_desk.py``.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import proposal_summary
from karkas_ai.services.auth import required_role
from karkas_ai.services.eh_table_service import list_eh_openings
from karkas_ai.services.llm_gateway import LlmGateway, LlmResult, LlmUnavailable, Route

REPO = Path(__file__).resolve().parents[1]
TABLE = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad/eh_table.csv")
CALC = Path("02_WORK_IN_PROGRESS/D04_Custom_Fabrication/calc_fabrication_yangibazar.py")
WINDOW_PRICE_USD_M2 = 145.0  # the window line of the fabrication calc


class FakeModel:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = False

    async def complete(self, model_class: str, messages: list[dict[str, str]], **kw: Any) -> Any:
        self.calls.append({"class": model_class, "messages": messages, **kw})
        if self.fail:
            raise LlmUnavailable("Шлюз моделей недоступен.")
        route = Route(model_class, "luna-smart", "openai/luna-smart", "", None, True, False)  # type: ignore[arg-type]
        return LlmResult(
            text="Окно станет шире; проём не начат. Нужна подпись инженера по перемычке.",
            route=route,
            latency_ms=5,
            trace_id="trace-summary",
        )


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    fake = FakeModel()

    async def complete(self: LlmGateway, model_class: str, messages: list, **kw: Any) -> Any:
        return await fake.complete(model_class, messages, **kw)

    monkeypatch.setattr(LlmGateway, "complete", complete)
    return fake


def _object(tmp_path: Path) -> TestClient:
    for rel in (TABLE, CALC):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, tmp_path / rel)
    (tmp_path / "00_MASTER_CONTEXT").mkdir()
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        "# Паспорт\n\n- **Object Name:** Дом у реки\n", "utf-8"
    )
    pkg = tmp_path / "03_DELIVERABLES" / "PKG_03_Fabrication"
    pkg.mkdir(parents=True)
    (pkg / "package_meta.json").write_text('{"current_version": "v1.4"}', "utf-8")
    cfg = Settings(repo_root=tmp_path, auth_disabled=True)
    return TestClient(create_app(cfg))


def _digest(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def _issue_with_proposal(client: TestClient, width_mm: float) -> dict[str, Any]:
    issue = client.post(
        "/api/issues",
        data={
            "title": "Окно О8 на кухне расширить",
            "location": '{"element_mark": "О8", "room_num": 8}',
            "affected_domains": '["D02_Electrical_Automation"]',
            "red_zone": "true",
        },
    )
    assert issue.status_code == 200, issue.text
    made = client.post(
        f"/api/issues/{issue.json()['id']}/proposals",
        json={"element_mark": "О8", "width_mm": width_mm, "note": "На кухне темно"},
    )
    assert made.status_code == 200, made.text
    return made.json()


def _wait_summary(client: TestClient, issue_id: int) -> dict[str, Any]:
    """Wait for the summary run to end (the service signals it), then read the issue once."""
    proposal_id = client.get(f"/api/issues/{issue_id}").json()["proposals"][0]["id"]
    done = proposal_summary.wait_until_done(proposal_id, timeout_s=30)
    assert done, "the ИИ-ГИП did not finish the summary"
    issue: dict[str, Any] = client.get(f"/api/issues/{issue_id}").json()
    assert not issue["proposals"][0]["ai_summary_working"]
    return issue


def test_what_changes_is_a_trial_recalculation_and_nothing_is_written(
    tmp_path: Path, model: FakeModel
) -> None:
    with _object(tmp_path) as client:  # one loop for the background summary
        o8 = next(o for o in list_eh_openings(tmp_path) if o.mark == "О8")
        issue = _issue_with_proposal(client, o8.width_mm + 200)
        _wait_summary(client, issue["id"])
        before = _digest(tmp_path)

        effect = client.get(
            f"/api/issues/{issue['id']}/proposals/{issue['proposals'][0]['id']}/effect"
        )
        assert effect.status_code == 200, effect.text
        body = effect.json()

        # The window line of the calc: area difference × price per m², rounded as the calc does.
        area = round(o8.width_mm * o8.height_mm / 1e6, 2)
        wider = round((o8.width_mm + 200) * o8.height_mm / 1e6, 2)
        assert body["budget_delta_usd"] == pytest.approx(
            (wider - area) * WINDOW_PRICE_USD_M2, abs=0.02
        )
        assert body["budget_delta_with_reserve_usd"] == pytest.approx(
            body["budget_delta_usd"] * 1.15, abs=0.02
        )
        assert body["schedule_days"] is None and body["schedule_note"]
        assert body["packages"] == ["Изделия и мебель"]
        sections = {r["domain"]: r for r in body["rows"]}
        assert sections["Конструкции"]["needs_signature"] is True
        assert "Электрика" in sections
        assert body["size_source"] == "Замер на объекте"
        assert _digest(tmp_path) == before  # a trial: no file of the object changed


def test_summary_is_prepared_in_the_background_and_waits_when_the_gateway_is_down(
    tmp_path: Path, model: FakeModel
) -> None:
    with _object(tmp_path) as client:  # one loop for the background summary
        model.fail = True
        issue = _issue_with_proposal(client, 1500)
        proposal = _wait_summary(client, issue["id"])["proposals"][0]
        assert proposal["ai_summary"] == "" and "недоступен" in proposal["ai_summary_wait"]

        model.fail = False
        again = client.post(f"/api/issues/{issue['id']}/proposals/{proposal['id']}/summary")
        assert again.status_code == 200, again.text
        proposal = _wait_summary(client, issue["id"])["proposals"][0]
        assert "подпись инженера" in proposal["ai_summary"] and proposal["ai_summary_wait"] == ""

        call = model.calls[-1]
        assert call["class"] == "work" and call["task"] == "proposal-summary"
        asked = call["messages"][-1]["content"]
        assert (
            "Смета: +" in asked and "Нужна подпись инженера" in asked and "На кухне темно" in asked
        )
        assert (
            required_role("POST", f"/api/issues/1/proposals/{proposal['id']}/summary") == "foreman"
        )


def test_waiting_on_others_and_the_kind_of_issue_in_the_list(
    tmp_path: Path, model: FakeModel
) -> None:
    with _object(tmp_path) as client:  # one loop for the background summary
        issue = _issue_with_proposal(client, 1500)
        _wait_summary(client, issue["id"])
        plain = client.post("/api/issues", data={"title": "Вопрос по розеткам"}).json()
        listed = {i["id"]: i for i in client.get("/api/issues").json()}
        assert listed[issue["id"]]["has_proposal"] is True
        assert listed[plain["id"]]["has_proposal"] is False
        assert listed[plain["id"]]["took_part"] is True  # opened by this viewer
